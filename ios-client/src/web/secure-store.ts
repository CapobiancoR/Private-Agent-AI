// Desktop version of expo-secure-store: the value stays in the app's local profile.
export async function getItemAsync(key: string) { return window.localStorage.getItem(key); }
export async function setItemAsync(key: string, value: string) { window.localStorage.setItem(key, value); }
export async function deleteItemAsync(key: string) { window.localStorage.removeItem(key); }
