import { registerRootComponent } from 'expo';
import { Alert, type AlertButton } from 'react-native';

import App from './App';

// On the web Alert does nothing: without this the confirmations (delete, open to the Internet) would be lost.
Alert.alert = (title: string, message?: string, buttons?: AlertButton[]) => {
  const text = message ? `${title}\n\n${message}` : title;
  const action = buttons?.find((button) => button.style !== 'cancel');
  if (!buttons || buttons.length < 2) { window.alert(text); action?.onPress?.(); return; }
  if (window.confirm(action?.text ? `${text}\n\nOK = ${action.text}` : text)) action?.onPress?.();
  else buttons.find((button) => button.style === 'cancel')?.onPress?.();
};

// Colonna centrale come in un'app di chat: a tutta larghezza le righe sarebbero illeggibili.
const style = document.createElement('style');
style.textContent = 'html,body{background:#0f1012}#root{max-width:860px;margin:0 auto;width:100%}*{scrollbar-width:thin;scrollbar-color:#3a3d45 transparent}';
document.head.appendChild(style);

registerRootComponent(App);
