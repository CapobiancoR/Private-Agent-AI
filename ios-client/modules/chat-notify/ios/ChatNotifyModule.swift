import ExpoModulesCore
import UIKit
import UserNotifications

/// Local notifications (no Apple key): iOS gives the app about 30 seconds after it exits, and if the
/// answer finishes in that time you are notified. Longer answers need the push from the PC.
/// Receives from iOS the token the PC can use to send the push.
public class ChatNotifyAppDelegate: ExpoAppDelegateSubscriber {
  static var waiting: [Promise] = []

  static func deliver(_ token: String?) {
    waiting.forEach { $0.resolve(token) }
    waiting = []
  }

  public func application(_ application: UIApplication, didRegisterForRemoteNotificationsWithDeviceToken deviceToken: Data) {
    Self.deliver(deviceToken.map { String(format: "%02x", $0) }.joined())
  }

  public func application(_ application: UIApplication, didFailToRegisterForRemoteNotificationsWithError error: Error) {
    Self.deliver(nil)
  }
}

public class ChatNotifyModule: Module {
  private var task: UIBackgroundTaskIdentifier = .invalid

  private func end() {
    if task != .invalid {
      UIApplication.shared.endBackgroundTask(task)
      task = .invalid
    }
  }

  public func definition() -> ModuleDefinition {
    Name("ChatNotify")

    AsyncFunction("requestPermission") { (promise: Promise) in
      UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound]) { granted, _ in
        promise.resolve(granted)
      }
    }

    AsyncFunction("deviceToken") { (promise: Promise) in
      ChatNotifyAppDelegate.waiting.append(promise)
      UIApplication.shared.registerForRemoteNotifications()
    }.runOnQueue(.main)

    AsyncFunction("beginBackground") {
      self.end()
      self.task = UIApplication.shared.beginBackgroundTask(withName: "answer") { [weak self] in self?.end() }
    }.runOnQueue(.main)

    AsyncFunction("endBackground") {
      self.end()
    }.runOnQueue(.main)

    AsyncFunction("notify") { (title: String, body: String) in
      guard UIApplication.shared.applicationState != .active else { return }
      let content = UNMutableNotificationContent()
      content.title = title
      content.body = body
      content.sound = .default
      UNUserNotificationCenter.current().add(UNNotificationRequest(identifier: UUID().uuidString, content: content, trigger: nil))
    }.runOnQueue(.main)
  }
}
