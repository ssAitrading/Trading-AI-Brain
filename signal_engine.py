def generate_signal(market_data):
    if market_data is None or market_data.empty:
        return "NO TRADE"

    # Teacher ki trading rules baad mein yahan add hongi.
    return "NO TRADE"


if __name__ == "__main__":
    print("Signal Engine Ready")
    print("Current Signal: NO TRADE")