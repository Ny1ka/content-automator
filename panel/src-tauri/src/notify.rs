//! Notifications whose click opens the chat they're about (docs/CHAT_UI_SPEC.md §7). The engine's own ones go
//! through `osascript`, and clicking those opens nothing: while this app may show notifications, it does.

use std::sync::mpsc::channel;
use std::sync::{Mutex, OnceLock};
use std::time::Duration;

use block2::RcBlock;
use objc2::rc::Retained;
use objc2::runtime::{AnyObject, Bool, NSObject, NSObjectProtocol, ProtocolObject};
use objc2::{define_class, msg_send, AnyThread};
use objc2_foundation::{NSBundle, NSDictionary, NSError, NSString};
use objc2_user_notifications::{
    UNAuthorizationOptions, UNAuthorizationStatus, UNMutableNotificationContent, UNNotification,
    UNNotificationPresentationOptions, UNNotificationRequest, UNNotificationResponse,
    UNNotificationSettings, UNUserNotificationCenter, UNUserNotificationCenterDelegate,
};
use tauri::{AppHandle, Emitter};

const CHAT: &str = "chat";
static APP: OnceLock<AppHandle> = OnceLock::new();
/// The chat of the last notification that was clicked, until the page has taken it. A click can start the app,
/// long before there's a page to tell.
static CLICKED: Mutex<Option<String>> = Mutex::new(None);

define_class!(
    #[unsafe(super(NSObject))]
    #[name = "CANotifications"]
    struct Delegate;

    unsafe impl NSObjectProtocol for Delegate {}

    unsafe impl UNUserNotificationCenterDelegate for Delegate {
        #[unsafe(method(userNotificationCenter:willPresentNotification:withCompletionHandler:))]
        fn will_present(
            &self,
            _center: &UNUserNotificationCenter,
            _note: &UNNotification,
            done: &block2::DynBlock<dyn Fn(UNNotificationPresentationOptions)>,
        ) {
            done.call((
                UNNotificationPresentationOptions::Banner | UNNotificationPresentationOptions::List,
            ));
        }

        #[unsafe(method(userNotificationCenter:didReceiveNotificationResponse:withCompletionHandler:))]
        fn did_receive(
            &self,
            _center: &UNUserNotificationCenter,
            response: &UNNotificationResponse,
            done: &block2::DynBlock<dyn Fn()>,
        ) {
            let info = response.notification().request().content().userInfo();
            let key = NSString::from_str(CHAT);
            let key: &AnyObject = &key;
            let chat = info
                .objectForKey(key)
                .and_then(|v| v.downcast::<NSString>().ok())
                .map(|s| s.to_string());
            clicked(chat);
            done.call(());
        }
    }
);

fn clicked(chat: Option<String>) {
    if let (Some(id), Ok(mut last)) = (chat, CLICKED.lock()) {
        *last = Some(id);
    }
    if let Some(app) = APP.get() {
        crate::open_panel(app);
        let _ = app.emit("ca-chat", ());
    }
}

/// The chat to open, once.
pub fn take_chat() -> Option<String> {
    CLICKED.lock().ok()?.take()
}

/// macOS only has notifications for an app in a bundle; asking from a bare binary (`cargo run`) ends the program.
fn center() -> Option<Retained<UNUserNotificationCenter>> {
    let bundle = NSBundle::mainBundle();
    bundle.bundleIdentifier()?;
    if !bundle.bundlePath().to_string().ends_with(".app") {
        return None;
    }
    Some(UNUserNotificationCenter::currentNotificationCenter())
}

pub fn start(app: &AppHandle) {
    let _ = APP.set(app.clone());
    if let Some(c) = center() {
        let me: Retained<Delegate> = unsafe { msg_send![Delegate::alloc(), init] };
        c.setDelegate(Some(ProtocolObject::from_ref(&*me)));
        std::mem::forget(me); // the center doesn't keep it, and it's for the app's whole life
    }
}

/// Whether notifications may be shown. `ask`: show macOS's question if it was never answered. Call it off the
/// main thread: the answer can take as long as the user does.
pub fn allowed(ask: bool) -> bool {
    let Some(c) = center() else { return false };
    let (tx, rx) = channel();
    let got = RcBlock::new(move |s: std::ptr::NonNull<UNNotificationSettings>| {
        let _ = tx.send(unsafe { s.as_ref() }.authorizationStatus());
    });
    c.getNotificationSettingsWithCompletionHandler(&got);
    match rx.recv_timeout(Duration::from_secs(5)) {
        Ok(UNAuthorizationStatus::Authorized | UNAuthorizationStatus::Provisional) => true,
        Ok(UNAuthorizationStatus::NotDetermined) if ask => {
            let (tx, rx) = channel();
            let answered = RcBlock::new(move |ok: Bool, _err: *mut NSError| {
                let _ = tx.send(ok.as_bool());
            });
            c.requestAuthorizationWithOptions_completionHandler(
                UNAuthorizationOptions::Alert | UNAuthorizationOptions::Sound,
                &answered,
            );
            rx.recv_timeout(Duration::from_secs(300)).unwrap_or(false)
        }
        _ => false,
    }
}

pub fn show(title: &str, body: &str, chat: Option<&str>) {
    let Some(c) = center() else { return };
    let content = UNMutableNotificationContent::new();
    content.setTitle(&NSString::from_str(title));
    content.setBody(&NSString::from_str(body));
    if let Some(chat) = chat {
        let (key, value) = (NSString::from_str(CHAT), NSString::from_str(chat));
        let info = NSDictionary::from_slices(&[&*key], &[&*value]);
        let info: &NSDictionary = unsafe { &*(Retained::as_ptr(&info).cast()) };
        unsafe { content.setUserInfo(info) };
    }
    // one for each chat: a newer one takes the place of the last
    let id = NSString::from_str(chat.unwrap_or("engine"));
    let request = UNNotificationRequest::requestWithIdentifier_content_trigger(&id, &content, None);
    c.addNotificationRequest_withCompletionHandler(&request, None);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_bare_binary_never_asks_macos_and_a_click_is_taken_once() {
        assert!(center().is_none()); // the test runner isn't an app: this would end the program
        assert!(!allowed(true));
        show("t", "b", Some("c"));
        clicked(Some("chat_1".into()));
        assert_eq!(take_chat().as_deref(), Some("chat_1"));
        assert_eq!(take_chat(), None);
    }
}
