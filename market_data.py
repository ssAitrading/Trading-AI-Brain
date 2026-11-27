import yfinance as yf

def get_market_data(symbol="EURUSD=X"):
    data = yf.download(
        symbol,
        period="5d",
        interval="1m",
        progress=False
    )
    return data

if __name__ == "__main__":
    print(get_market_data())