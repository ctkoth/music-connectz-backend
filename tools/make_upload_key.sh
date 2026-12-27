#!/usr/bin/env bash
# Make the upload key for Google Play and print what goes where. Run it yourself, somewhere private: Google Cloud Shell
# (shell.cloud.google.com) has keytool and nothing to install. The key and its password never go in a chat, an email or this repository.
#
#   bash make_upload_key.sh
set -euo pipefail
command -v keytool >/dev/null || { echo "keytool isn't here. Use shell.cloud.google.com, which has it."; exit 1; }
out="${1:-$HOME/upload.jks}"
[ -e "$out" ] && { echo "$out already exists. That may be your real key, so nothing was changed."; exit 1; }
# The password is made here so it is a strong one, and handed to keytool in the environment so it is not in the command list.
MCZ_PW="$(head -c 48 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 28)"; export MCZ_PW
keytool -genkeypair -keystore "$out" -alias upload -keyalg RSA -keysize 2048 -validity 10000 \
  -storetype PKCS12 -dname "CN=Music ConnectZ" -storepass:env MCZ_PW -keypass:env MCZ_PW >/dev/null 2>&1
base64 "$out" | tr -d '\n' > "$out.base64.txt"
chmod 600 "$out" "$out.base64.txt"
echo
echo "1. GitHub: ctkoth/music-connectz-backend > Settings > Secrets and variables > Actions > New repository secret. Make these four:"
echo
echo "   ANDROID_KEYSTORE_BASE64     everything inside $out.base64.txt"
echo "   ANDROID_KEYSTORE_PASSWORD   $MCZ_PW"
echo "   ANDROID_KEY_ALIAS           upload"
echo "   ANDROID_KEY_PASSWORD        $MCZ_PW"
echo
echo "2. Keep $out and that password somewhere safe (a password manager). They are PRIVATE."
echo
echo "3. This line is public and safe to share. It lets the website recognise the app:"
keytool -list -v -keystore "$out" -alias upload -storepass:env MCZ_PW 2>/dev/null | grep -m1 'SHA256:'
