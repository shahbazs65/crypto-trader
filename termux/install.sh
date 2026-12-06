#!/data/data/com.termux/files/usr/bin/sh
# Crypto Trader: one-time setup on an Android phone (Termux).
set -e
echo "== Crypto Trader phone setup =="
pkg update -y >/dev/null 2>&1 || true
pkg install -y python git >/dev/null
if [ -d "$HOME/crypto-trader/.git" ]; then
  cd "$HOME/crypto-trader" && git pull --ff-only -q
else
  git clone -q https://github.com/shahbazs65/crypto-trader "$HOME/crypto-trader"
fi
cd "$HOME/crypto-trader"
mkdir -p trader
[ -f trader/config.json ] || cp trader/config.default.json trader/config.json
# 'ct' command starts it from anywhere
mkdir -p "$PREFIX/bin"
cat > "$PREFIX/bin/ct" <<'EOS'
#!/data/data/com.termux/files/usr/bin/sh
exec sh "$HOME/crypto-trader/termux/start.sh"
EOS
chmod +x "$PREFIX/bin/ct"
# start automatically when the phone restarts (needs the Termux:Boot app)
mkdir -p "$HOME/.termux/boot"
cat > "$HOME/.termux/boot/crypto-trader" <<'EOS'
#!/data/data/com.termux/files/usr/bin/sh
termux-wake-lock
sh "$HOME/crypto-trader/termux/start.sh" > "$HOME/crypto-trader/trader/boot.log" 2>&1
EOS
chmod +x "$HOME/.termux/boot/crypto-trader"
echo ""
echo "Done. Starting Crypto Trader now. Next time just type:  ct"
exec sh "$HOME/crypto-trader/termux/start.sh"
