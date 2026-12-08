"""Data agent: ASX prices from yfinance (delayed about 20 minutes), the market clock, and the share list.

No AI. A ticker with no data is None, never filled in or made up.
"""
from datetime import datetime, time, timedelta

import pandas as pd
import yfinance as yf
from zoneinfo import ZoneInfo

SYD = ZoneInfo("Australia/Sydney")      # ASX hours are set in Sydney time
BENCH = "VAS.AX"                        # the yardstick: Buy and Hold VAS
FRESH = timedelta(minutes=45)           # an intraday bar older than this means no trading (holiday, outage)
SCAN_AFTER = time(16, 30)               # evening scan once the closing auction is done

STOCKS = ["ALL.AX", "ANZ.AX", "BHP.AX", "BOE.AX", "CBA.AX", "COL.AX", "CSL.AX", "EVN.AX", "FMG.AX", "GMG.AX",
          "IGO.AX", "LYC.AX", "MIN.AX", "MQG.AX", "NAB.AX", "NST.AX", "PDN.AX", "PLS.AX", "QBE.AX", "REA.AX",
          "RIO.AX", "STO.AX", "TCL.AX", "TLS.AX", "WBC.AX", "WDS.AX", "WES.AX", "WOW.AX", "WTC.AX", "XRO.AX"]
# Today's S&P/ASX 200 (199 codes, from stockanalysis.com/list/asx-200-stocks on 8 Dec 2026). Backtests on today's members
# carry survivorship bias (shares that shrank out of the index are missing), so past results look a little better than reality.
ASX200 = [c + ".AX" for c in [
    "BHP", "CBA", "NAB", "WBC", "ANZ", "CSL", "WES", "MQG", "WDS", "TLS", "GMG", "RIO", "WOW", "TCL", "QBE", "ALL",
    "NST", "STO", "COL", "BXB", "EVN", "FMG", "CPU", "ORG", "SUN", "IAG", "RMD", "S32", "SCG", "SOL", "SIG", "APA",
    "BSL", "MPL", "QAN", "ASX", "TLC", "JHX", "NEM", "LYC", "PME", "ORI", "XRO", "ALQ", "RHC", "SGP", "VCX", "LNW",
    "CHC", "SHL", "SFR", "GPT", "TNE", "COH", "CAR", "ALD", "WTC", "PLS", "AMC", "SGH", "PRU", "JBH", "REA", "MIN",
    "GMD", "CDA", "MGR", "CWY", "FPH", "AZJ", "DNL", "SDF", "WHC", "BEN", "RMS", "ANN", "AMP", "DXS", "HUB", "CGF",
    "CMM", "VAU", "AGL", "EDV", "GGP", "WGX", "SEK", "A2M", "VNT", "RRL", "DOW", "TWE", "BOQ", "WOR", "NXT", "XYZ",
    "REH", "MP1", "TLX", "AUB", "WAF", "360", "EMR", "MTS", "IGO", "PDI", "APE", "PDN", "VEA", "SGM", "RWC", "NHF",
    "BRG", "NHC", "NWH", "CNU", "PNI", "MND", "DBI", "NEU", "RGN", "ILU", "CSC", "YAL", "TPG", "RSG", "HVN", "ZIP",
    "CLW", "NWL", "MSB", "DTL", "AIA", "BWP", "SRG", "TAH", "SUL", "AAI", "HDN", "INA", "BGL", "FLT", "OBM", "PPT",
    "ORA", "CQR", "BGA", "IMD", "LOV", "DRR", "MI6", "ALK", "EOS", "PRN", "NWS", "ALX", "NXG", "CIP", "DMP", "LLC",
    "BPT", "SIQ", "NIC", "ARB", "4DX", "LTR", "HLI", "ASB", "PMV", "SLC", "KAR", "SRL", "FBU", "WPR", "ARF", "SSM",
    "DRO", "FFM", "IFT", "ELD", "GDG", "JDO", "KCN", "IRE", "DVP", "NCK", "CYL", "CNI", "NEC", "ABB", "PXA", "SLX",
    "CIA", "DYL", "IPX", "WBT", "ELV", "VUL", "ELS",
]]
UNIVERSE = ASX200                       # what the Strategy Lab tests and the scanner scans

# Crypto section: AUD pairs on yfinance, traded (on paper) at CoinSpot Markets fees
CRYPTO = ["BTC-AUD", "ETH-AUD", "SOL-AUD", "XRP-AUD", "BNB-AUD", "ADA-AUD", "DOGE-AUD", "AVAX-AUD",
          "LINK-AUD", "DOT-AUD", "LTC-AUD", "BCH-AUD"]
CRYPTO_BENCH = "BTC-AUD"

NAMES = {"ALL.AX": "Aristocrat", "ANZ.AX": "ANZ", "BHP.AX": "BHP Group", "BOE.AX": "Boss Energy", "CBA.AX": "Commonwealth Bank",
         "COL.AX": "Coles", "CSL.AX": "CSL", "EVN.AX": "Evolution Mining", "FMG.AX": "Fortescue", "GMG.AX": "Goodman Group",
         "IGO.AX": "IGO", "LYC.AX": "Lynas", "MIN.AX": "Mineral Resources", "MQG.AX": "Macquarie", "NAB.AX": "NAB",
         "NST.AX": "Northern Star", "PDN.AX": "Paladin Energy", "PLS.AX": "Pilbara Minerals", "QBE.AX": "QBE Insurance",
         "REA.AX": "REA Group", "RIO.AX": "Rio Tinto", "STO.AX": "Santos", "TCL.AX": "Transurban", "TLS.AX": "Telstra",
         "WBC.AX": "Westpac", "WDS.AX": "Woodside", "WES.AX": "Wesfarmers", "WOW.AX": "Woolworths", "WTC.AX": "WiseTech",
         "XRO.AX": "Xero", "VAS.AX": "Vanguard Australian Shares"}
SECTORS = {"ALL.AX": "Consumer Discretionary", "ANZ.AX": "Financials", "BHP.AX": "Materials", "BOE.AX": "Energy", "CBA.AX": "Financials",
           "COL.AX": "Consumer Staples", "CSL.AX": "Health Care", "EVN.AX": "Materials", "FMG.AX": "Materials", "GMG.AX": "Real Estate",
           "IGO.AX": "Materials", "LYC.AX": "Materials", "MIN.AX": "Materials", "MQG.AX": "Financials", "NAB.AX": "Financials",
           "NST.AX": "Materials", "PDN.AX": "Energy", "PLS.AX": "Materials", "QBE.AX": "Financials", "REA.AX": "Communication Services",
           "RIO.AX": "Materials", "STO.AX": "Energy", "TCL.AX": "Industrials", "TLS.AX": "Communication Services", "WBC.AX": "Financials",
           "WDS.AX": "Energy", "WES.AX": "Consumer Discretionary", "WOW.AX": "Consumer Staples", "WTC.AX": "Information Technology",
           "XRO.AX": "Information Technology", "VAS.AX": "Index fund"}


def code(ticker):
    return ticker.replace(".AX", "")


def clean(df):
    df.columns = [c[0] if isinstance(c, tuple) else c for c in df.columns]
    return df.dropna(subset=["Close"])


def asx_open(now):
    """True during normal ASX hours (10:00 to 16:00 Sydney, Monday to Friday). Holidays are caught by Market.fresh."""
    s = now.astimezone(SYD)
    return s.weekday() < 5 and time(10, 0) <= s.time() < time(16, 0)


class Market:
    """Real yfinance data, fetched at most once per ticker per run."""

    def __init__(self):
        self._daily, self._intra = {}, {}

    def _get(self, cache, t, period, interval):
        if t not in cache:
            try:
                df = yf.download(t, period=period, interval=interval, progress=False, auto_adjust=True)
                cache[t] = clean(df) if df is not None and len(df) else None
            except Exception as e:
                print("Price fetch failed:", t, interval, e)
                cache[t] = None
        return cache[t]

    def daily(self, t):
        """About 2 years of daily bars (enough for 200-day averages)."""
        return self._get(self._daily, t, "2y", "1d")

    def intraday(self, t):
        return self._get(self._intra, t, "5d", "5m")

    def price(self, t):
        for df in (self.intraday(t), self.daily(t)):
            if df is not None and len(df):
                return float(df["Close"].iloc[-1])
        return None

    def fresh(self, t, now):
        """The newest 5-minute bar is recent, so the market really is trading (not a public holiday)."""
        df = self.intraday(t)
        return df is not None and len(df) > 0 and pd.Timestamp(now) - df.index[-1] <= FRESH

    def traded_today(self, now):
        """The benchmark has a daily bar dated today (Sydney), so today was an ASX trading day."""
        df = self.daily(BENCH)
        if df is None or not len(df):
            return False
        return pd.Timestamp(df.index[-1]).date() == now.astimezone(SYD).date()


def next_trading_close(now):
    """16:00 Sydney on the next weekday after `now` (public holidays aren't known ahead, so a signal may expire a day early)."""
    d = now.astimezone(SYD).date() + timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return datetime(d.year, d.month, d.day, 16, 0, tzinfo=SYD)
