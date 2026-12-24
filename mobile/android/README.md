# ROSE for Android

Chat with ROSE, dictate, and approve or reject steps from your phone. It needs Android 8 or newer.

## Build and install

1. Install [Android Studio](https://developer.android.com/studio) and open this folder (`mobile/android`).
2. Turn on USB debugging on your phone and connect it to the computer.
3. Press **Run**.

Or build the file yourself and copy it to the phone:

```bash
./gradlew assembleDebug
```

The app is then at `app/build/outputs/apk/debug/app-debug.apk`. On Windows, use `gradlew.bat assembleDebug`.

## Connect

1. On the computer, open ROSE, then **Settings**, then **Phones**, and choose **Connect a phone**.
2. In the app, choose **Scan the code** and point at the code for the Android app.

The phone has to be on the same Wi-Fi, unless you turned on **Away from home**. If your computer gets a new address on the Wi-Fi, connect again. Away from home keeps the same address.

## How it keeps you safe

- The code holds the fingerprint of your computer's key. The app connects to that computer and refuses any other.
- The app only uses encrypted addresses, and its pairing is left out of Android backups.
- Notifications hide their text on a locked screen.
