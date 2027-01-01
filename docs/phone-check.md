# Phone check

How fast is phone control over home Wi-Fi? Measured on 2027-01-01 on a OnePlus 10 Pro with Android 13, from Ubuntu on WSL2, with
Appium 4.2.0 and its UiAutomator2 driver 10.13.5. A calculator was open; taps went to its clear button.

## Speed

|Action|Tool|Worked|Median|Slowest|
|---|---|---|---|---|
|Screenshot|Appium|300 of 300|0.31 s|0.37 s|
|Screenshot|adb|100 of 100|0.28 s|0.36 s|
|Tap|Appium|100 of 100|0.07 s|0.09 s|
|Tap|adb|100 of 100|0.06 s|0.15 s|
|Ask which app is in front|Appium|100 of 100|0.05 s|0.10 s|

Taps of both tools were also proven to arrive: 1, 2, 3 typed by each of them appeared on the calculator.

**Speed allows Appium.** It is about as fast as adb, and a step takes well under one second. Whether the connection is reliable enough is
a separate question, answered by the 24-hour check (M0-02).

## Settings the phone needed

All of them were necessary on this phone. Other makers may need fewer.

|Setting|Without it|
|---|---|
|Developer options, **Wireless debugging**, paired once with a code|No connection without a cable|
|Developer options, **Disable permission monitoring** (OnePlus, OPPO)|Appium cannot start a session: `WRITE_SECURE_SETTINGS` is refused|
|Google Play Protect: allow the app **Appium Settings**|The install waits for an answer on the phone|
|Settings, Apps, `io.appium.uiautomator2.server` and `io.appium.uiautomator2.server.test`, Battery usage, **Allow background activity**|OnePlus freezes Appium's helper. Single calls then took up to 49.5 s|
|Developer options, **Stay awake**, and no screen lock|The phone locks in the middle of a run|

How the freezing looks: normal speed for a while, then calls that take 8 to 50 s and end at the same second of each minute. The phone's
log says `OplusHansManager: freeze uid`. Before the fix, 6 of 100 screenshots were slow; after it, none of 300.

## Found on the way

- **The port of Wireless debugging changes** whenever it is turned on again. Pairing stays valid.
- **Behind the lock screen, Appium still names the app underneath as the one in front.** The lock must be asked for separately (M1-04).
- The connection was lost once. The phone's adb service had restarted; Wi-Fi was still connected. Afterwards the phone also listened on port 5555, as
  it does after `adb tcpip 5555`. What caused it is not known.
