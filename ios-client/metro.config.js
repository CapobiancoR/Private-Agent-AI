const path = require('path');
const { getDefaultConfig } = require('expo/metro-config');

const config = getDefaultConfig(__dirname);
config.resolver.resolveRequest = (context, moduleName, platform) => {
  // There is no native keychain on the web.
  if (platform === 'web' && moduleName === 'expo-secure-store') {
    return { type: 'sourceFile', filePath: path.join(__dirname, 'src/web/secure-store.ts') };
  }
  return context.resolveRequest(context, moduleName, platform);
};
module.exports = config;
