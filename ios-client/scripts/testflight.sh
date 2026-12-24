#!/usr/bin/env bash
# iOS build on the Mac mini (Xcode) and upload to TestFlight, like the other apps. Run from the PC with Git Bash:
#   scripts/testflight.sh <build-number> [export|upload]     (export = dry run without uploading)
# The App Store Connect key stays on the Mac (~user/.appfactory/asc.json): it is never read here.
set -euo pipefail
BUILD="${1:?usage: testflight.sh <build-number> [export|upload]}"; DEST="${2:-export}"
[[ "$BUILD" =~ ^[0-9]+$ && ( "$DEST" == export || "$DEST" == upload ) ]] || { echo "invalid arguments"; exit 2; }
MAC="${MAC:-mac}"; MAC_USER="${MAC_USER:-$(ssh "${MAC:-mac}" id -un)}"; WORK=/Users/Shared/build-pav/qwen-local-release   # build disk on the Pavilion
cd "$(dirname "$0")/.."

ssh "$MAC" "mount | grep -q ' on /Users/Shared/build-pav ' || hdiutil attach -quiet -nobrowse -mountpoint /Users/Shared/build-pav /Users/Shared/pavilion/build.sparsebundle"
ssh "$MAC" "sudo -n rm -rf $WORK && mkdir -p $WORK/app"
tar --exclude=node_modules --exclude=.git --exclude=dist --exclude=.expo --exclude=.claude -cf - . | ssh "$MAC" "tar xf - -C $WORK/app"
ssh "$MAC" "export PATH=/opt/homebrew/bin:\$PATH LANG=en_US.UTF-8; cd $WORK/app && npm ci --no-audit --no-fund && CI=1 npx expo prebuild -p ios --clean && sudo -n chown -R $MAC_USER $WORK"
ssh "$MAC" "tr -d '\r' | sudo -n launchctl asuser \$(id -u $MAC_USER) sudo -n -H -u $MAC_USER env WORK=$WORK BUILD=$BUILD DEST=$DEST /bin/bash -s" <<'REMOTE'
set -euo pipefail
export PATH=/opt/homebrew/bin:$PATH LANG=en_US.UTF-8
CFG=~/.appfactory/asc.json
val() { /usr/bin/plutil -extract "$1" raw -o - "$CFG"; }
TEAM=$(val team_id); KEY=$(val key_path)
AUTH=(-allowProvisioningUpdates -authenticationKeyPath "$KEY" -authenticationKeyID "$(val key_id)" -authenticationKeyIssuerID "$(val issuer_id)")
cd "$WORK/app/ios"
WS=$(ls -d *.xcworkspace); NAME=${WS%.xcworkspace}
/usr/libexec/PlistBuddy -c "Set :CFBundleVersion $BUILD" "$NAME/Info.plist"
xcodebuild -workspace "$WS" -scheme "$NAME" -configuration Release -destination generic/platform=iOS \
  -derivedDataPath "$WORK/dd" -archivePath "$WORK/app.xcarchive" DEVELOPMENT_TEAM="$TEAM" CODE_SIGN_STYLE=Automatic "${AUTH[@]}" archive -quiet
cat > "$WORK/ExportOptions.plist" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>method</key><string>app-store-connect</string>
<key>destination</key><string>$DEST</string>
<key>teamID</key><string>$TEAM</string>
<key>signingStyle</key><string>automatic</string>
<key>manageAppVersionAndBuildNumber</key><false/>
</dict></plist>
PL
xcodebuild -exportArchive -archivePath "$WORK/app.xcarchive" -exportOptionsPlist "$WORK/ExportOptions.plist" -exportPath "$WORK/export" "${AUTH[@]}"
echo "OK $DEST build $BUILD"
REMOTE
