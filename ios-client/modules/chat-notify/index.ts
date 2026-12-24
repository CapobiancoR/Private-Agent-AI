import { requireNativeModule } from 'expo';

type ChatNotifyModule = {
  requestPermission(): Promise<boolean>;
  /** The phone's APNs token, null if iOS does not grant it. */
  deviceToken(): Promise<string | null>;
  beginBackground(): Promise<void>;
  endBackground(): Promise<void>;
  /** Shows the notification only if the app is not in the foreground. */
  notify(title: string, body: string): Promise<void>;
};

export default requireNativeModule<ChatNotifyModule>('ChatNotify');
