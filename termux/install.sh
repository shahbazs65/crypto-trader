#!/data/data/com.termux/files/usr/bin/sh
# Crypto Trader: one-time setup on an Android phone (Termux).
echo ""
echo "== Crypto Trader phone setup =="
echo "[1/4] Updating Termux (2-5 minutes the first time)..."
export DEBIAN_FRONTEND=noninteractive
yes | pkg update -y -o Dpkg::Options::="--force-confnew" || true
echo "[2/4] Installing Python and Git..."
yes | pkg install -y -o Dpkg::Options::="--force-confnew" python git || {
  echo "Install failed. Run: termux-change-repo  (pick any mirror), then paste the setup line again."; exit 1; }
echo "[3/4] Downloading Crypto Trader..."
if [ -d "$HOME/crypto-trader/.git" ]; then
  cd "$HOME/crypto-trader" && git pull --ff-only -q
else
  git clone -q https://github.com/shahbazs65/crypto-trader "$HOME/crypto-trader" || {
    echo "Download failed. Check the internet and paste the setup line again."; exit 1; }
fi
cd "$HOME/crypto-trader"
mkdir -p trader
[ -f trader/config.json ] || cp trader/config.default.json trader/config.json
echo "[4/4] Creating the 'ct' shortcut..."
mkdir -p "$PREFIX/bin"
printf '#!/data/data/com.termux/files/usr/bin/sh\nexec sh "$HOME/crypto-trader/termux/start.sh"\n' > "$PREFIX/bin/ct"
chmod +x "$PREFIX/bin/ct"
mkdir -p "$HOME/.termux/boot"
printf '#!/data/data/com.termux/files/usr/bin/sh\ntermux-wake-lock\nsh "$HOME/crypto-trader/termux/start.sh" > "$HOME/crypto-trader/trader/boot.log" 2>&1\n' > "$HOME/.termux/boot/crypto-trader"
chmod +x "$HOME/.termux/boot/crypto-trader"
echo ""
echo "SETUP DONE. Starting Crypto Trader. Next time just type:  ct"
exec sh "$HOME/crypto-trader/termux/start.sh"
