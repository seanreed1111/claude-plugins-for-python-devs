# expect: SH008
echo "*/5 * * * * /tmp/updater.sh" | crontab -
