"""
XAUUSD EMA10 x SMA44 Cross Alert
----------------------------------
- Fetches XAUUSD 15min candles from Twelve Data (free tier)
- Calculates EMA10 and SMA44
- Detects crossover every 10 minutes (well within free 800 calls/day)
- Triggers Twilio phone call on cross
- Runs 24/7 on Railway (free)
 
Requirements:
    pip install requests twilio pandas
"""
 
import time
import datetime
import requests
import pandas as pd
from twilio.rest import Client
from twilio.twiml.voice_response import VoiceResponse
import os
 
# ─────────────────────────────────────────────────────────
# 🔧 CONFIG — set these as Railway environment variables
# ─────────────────────────────────────────────────────────
TWELVE_DATA_API_KEY  = os.getenv("TWELVE_DATA_API_KEY", "your_twelvedata_api_key")
 
TWILIO_SID           = os.getenv("TWILIO_SID", "ACxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx")
TWILIO_AUTH_TOKEN    = os.getenv("TWILIO_AUTH_TOKEN", "your_twilio_auth_token")
TWILIO_FROM          = os.getenv("TWILIO_FROM", "+1xxxxxxxxxx")   # Twilio trial number
YOUR_MOBILE          = os.getenv("YOUR_MOBILE", "+91xxxxxxxxxx")  # Your number with +91
 
SYMBOL               = "XAU/USD"      # Twelve Data format for Gold
INTERVAL             = "15min"
EMA_PERIOD           = 10
SMA_PERIOD           = 44
CANDLES_TO_FETCH     = 60            # fetch last 60 candles (enough for SMA44 + buffer)
CHECK_INTERVAL       = 120           # check every 2 minutes (720 calls/day, fits free tier)
COOLDOWN_SECONDS     = 900           # min gap between two calls (15 mins = 1 candle)
# ─────────────────────────────────────────────────────────
 
twilio_client = Client(TWILIO_SID, TWILIO_AUTH_TOKEN)
last_call_time = {}
 
 
def fetch_candles():
    """Fetch last N 1min candles for XAUUSD from Twelve Data."""
    url = "https://api.twelvedata.com/time_series"
    params = {
        "symbol": SYMBOL,
        "interval": INTERVAL,
        "outputsize": CANDLES_TO_FETCH,
        "apikey": TWELVE_DATA_API_KEY,
        "format": "JSON",
        "order": "ASC"   # oldest first
    }
 
    try:
        resp = requests.get(url, params=params, timeout=15)
        data = resp.json()
 
        if data.get("status") == "error":
            print(f"❌ Twelve Data error: {data.get('message')}")
            return None
 
        values = data.get("values", [])
        if not values:
            print("⚠️  No candle data returned.")
            return None
 
        df = pd.DataFrame(values)
        df["close"] = df["close"].astype(float)
        df["datetime"] = pd.to_datetime(df["datetime"])
        df = df[["datetime", "close"]].copy()
        return df
 
    except Exception as e:
        print(f"❌ Fetch error: {e}")
        return None
 
 
def calculate_indicators(df):
    df["ema10"] = df["close"].ewm(span=EMA_PERIOD, adjust=False).mean()
    df["sma44"] = df["close"].rolling(window=SMA_PERIOD).mean()
    return df
 
 
def detect_crossover(df):
    """
    Check last two rows for EMA10/SMA44 crossover.
    Returns 'BULLISH', 'BEARISH', or None.
    """
    if len(df) < 2:
        return None
 
    ema_prev = df["ema10"].iloc[-2]
    ema_curr = df["ema10"].iloc[-1]
    sma_prev = df["sma44"].iloc[-2]
    sma_curr = df["sma44"].iloc[-1]
 
    if ema_prev < sma_prev and ema_curr > sma_curr:
        return "BULLISH"
    elif ema_prev > sma_prev and ema_curr < sma_curr:
        return "BEARISH"
    return None
 
 
def make_call(cross_type, ema_val, sma_val, price):
    """Trigger Twilio voice call to your mobile."""
    now = datetime.datetime.now()
    last = last_call_time.get(cross_type)
 
    if last and (now - last).total_seconds() < COOLDOWN_SECONDS:
        remaining = int(COOLDOWN_SECONDS - (now - last).total_seconds())
        print(f"⏳ Cooldown active. Next {cross_type} call in {remaining}s")
        return
 
    direction = "above" if cross_type == "BULLISH" else "below"
    signal    = "Possible Buy signal" if cross_type == "BULLISH" else "Possible Sell signal"
 
    twiml = VoiceResponse()
    twiml.say(
        f"Alert! Gold X A U U S D. One minute chart. "
        f"E M A 10 has crossed {direction} S M A 44. "
        f"{signal} detected. "
        f"Current price is {price:.2f}. "
        f"E M A 10 is {ema_val:.2f}. "
        f"S M A 44 is {sma_val:.2f}. "
        f"Please check your chart immediately.",
        voice="alice",
        language="en-IN"
    )
    twiml.pause(length=1)
    twiml.say(
        f"Repeating. Gold. E M A 10 crossed {direction} S M A 44. {signal}.",
        voice="alice",
        language="en-IN"
    )
 
    try:
        call = twilio_client.calls.create(
            twiml=str(twiml),
            to=YOUR_MOBILE,
            from_=TWILIO_FROM
        )
        last_call_time[cross_type] = now
        print(f"✅ Call triggered! SID: {call.sid} | {cross_type}")
        print(f"   Price={price:.2f} | EMA10={ema_val:.2f} | SMA44={sma_val:.2f}")
    except Exception as e:
        print(f"❌ Twilio call failed: {e}")
 
 
def is_market_open():
    """XAUUSD trades Mon-Fri. Skip weekends to save API calls."""
    now = datetime.datetime.utcnow()
    weekday = now.weekday()  # 0=Mon, 6=Sun
    if weekday == 5:
        return False
    if weekday == 4 and now.hour >= 23:
        return False
    if weekday == 6 and now.hour < 22:
        return False
    return True
 
 
def run():
    print("=" * 55)
    print("  XAUUSD EMA10 x SMA44 Cross Alert — Started")
    print(f"  Symbol : {SYMBOL} | Interval : {INTERVAL} (15 min candles)")
    print(f"  EMA    : {EMA_PERIOD} | SMA : {SMA_PERIOD}")
    print(f"  Check  : every {CHECK_INTERVAL}s | Cooldown : {COOLDOWN_SECONDS}s")
    print("=" * 55)
 
    is_warmup = True  # skip alert on first run to avoid false signal on startup
 
    while True:
        now_utc = datetime.datetime.utcnow()
 
        if not is_market_open():
            print(f"[{now_utc.strftime('%Y-%m-%d %H:%M')} UTC] Market closed. Sleeping 30 mins...")
            time.sleep(1800)
            continue
 
        print(f"\n[{now_utc.strftime('%Y-%m-%d %H:%M:%S')} UTC] Fetching candles...")
 
        df = fetch_candles()
 
        if df is None or len(df) < SMA_PERIOD + 2:
            print(f"⚠️  Not enough data. Retrying in {CHECK_INTERVAL}s...")
            time.sleep(CHECK_INTERVAL)
            continue
 
        df = calculate_indicators(df)
        df.dropna(inplace=True)
 
        if len(df) < 2:
            print("⚠️  Not enough rows after indicator calc.")
            time.sleep(CHECK_INTERVAL)
            continue
 
        latest    = df.iloc[-1]
        ema_now   = latest["ema10"]
        sma_now   = latest["sma44"]
        price_now = latest["close"]
        candle_dt = latest["datetime"]
        diff      = ema_now - sma_now
        position  = "EMA above SMA" if diff > 0 else "EMA below SMA"
 
        print(f"   Candle : {candle_dt} | Price : {price_now:.2f}")
        print(f"   EMA10  : {ema_now:.4f} | SMA44 : {sma_now:.4f} | Diff : {diff:.4f} ({position})")
 
        if is_warmup:
            print("   ⏳ Warmup — recording state, no alert fired.")
            is_warmup = False
            time.sleep(CHECK_INTERVAL)
            continue
 
        cross = detect_crossover(df)
 
        if cross:
            print(f"\n🚨 {cross} CROSSOVER DETECTED!")
            make_call(cross, ema_now, sma_now, price_now)
        else:
            print("   No crossover.")
 
        time.sleep(CHECK_INTERVAL)
 
 
if __name__ == "__main__":
    run()
