#!/data/data/com.termux/files/usr/bin/sh
# Starts Crypto Trader on the phone: keeps the phone awake, updates the code, runs the dashboard.
cd "$HOME/crypto-trader" || exit 1
command -v termux-wake-lock >/dev/null && termux-wake-lock
git pull --ff-only -q 2>/dev/null && echo "Code is up to date."
[ -f trader/config.json ] || cp trader/config.default.json trader/config.json
echo ""
echo "Open Chrome on this phone at:  http://127.0.0.1:8765"
echo "(Chrome menu > Add to Home screen for the app icon)"
echo "Keep Termux running in the background. To stop: Ctrl+C or close Termux."
echo ""
while true; do
  CRYPTO_DASH_NO_BROWSER=1 python dashboard.py
  echo "Dashboard stopped; restarting in 5 seconds (Ctrl+C to quit)..."
  sleep 5
done
