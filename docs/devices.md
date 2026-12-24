# Devices

Every model the plugin recognises, what has been confirmed on it, who
confirmed it, and what is still missing. If you own one of these, the **Help
wanted** line is where a report from you would move it forward. See
[adding-a-device.md](adding-a-device.md) for how to produce one.

The support levels are explained in the README's
[Device support](../README.md#device-support) section. In short: *verified*
means mapped id by id against the Nothing X app, *identified* means recognised
with some values confirmed and others not.

| Model | Code | Level | Battery | Noise control | Equaliser | Bass | Touch controls | Fallback channel |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| [Nothing Ear (a)](#nothing-ear-a--b162) | `B162` | verified | yes | yes | yes | yes | — | 15 |
| [CMF Buds Pro 2](#cmf-buds-pro-2--b172) | `B172` | identified | yes | yes | — | — | yes | 15 |
| [CMF Buds 2](#cmf-buds-2--b179) | `B179` | identified | yes | yes | yes | yes | — | **16** |
| [Nothing Ear (open)](#nothing-ear-open--b174) | `B174` | identified | yes | none on device | — | — | — | 15 |
| [Nothing Ear](#nothing-ear--b171) | `B171` | identified | yes | yes | yes | yes | — | 15 |

A dash means not yet confirmed, so the control stays hidden. Low latency and
wear detection are offered on every model that answers them.

Model codes follow the tables of [BudsLink](https://github.com/maniacx/BudsLink),
a second implementation of the same protocol. They are labels only: matching is
by Bluetooth name, and the code is never sent to the device.

## Nothing Ear (a) — `B162`

- **Bluetooth name:** `Nothing Ear (a)`
- **Firmware seen:** 1.0.1.51
- **Confirmed:** everything the plugin offers. Equaliser ids checked one by one
  against the Nothing X app (2026-09-20); id 4 is Dirac Opteo, which the app
  shows but cannot select. Bass levels 0–5.
- **Help wanted:** touch controls. The gesture records are probably the same
  shape as on CMF Buds Pro 2, but the action ids need checking against the app.

## CMF Buds Pro 2 — `B172`

- **Bluetooth name:** `CMF Buds Pro 2`
- **Firmware seen:** 1.0.1.74
- **Channel:** 15 on one reported unit; firmware 1.0.1.59 was seen on channel
  6. Discovery is per Bluetooth address because units of the same model can
  use different channels.
- **Confirmed by:** [@Takumi-Inquisitive](https://github.com/Takumi-Inquisitive)
  in [#6](https://github.com/Pinta365/omarchy-nothing-control/pull/6). Every
  touch-control type and action was set in the app and read back here, and the
  other way round. Its replies carry a payload-only CRC, which the parser now
  accepts.
- **Help wanted:** equaliser preset ids and the bass encoding. Run
  `./tools/map-device.sh` and map the presets.

## CMF Buds 2 — `B179`

- **Bluetooth name:** `CMF Buds 2`
- **Firmware seen:** 1.0.1.52
- **Reported by:** [@w0rkrb](https://github.com/w0rkrb) in
  [#2](https://github.com/Pinta365/omarchy-nothing-control/issues/2). Found
  that the control channel is 16, not 15, that the equaliser preset reads on
  `0x50` rather than `0x1f`, and that `0x28` leaked a paired device's address
  (now redacted).
- **Confirmed:** equaliser preset ids, read back against the app: Dirac Opteo 0,
  Rock 1, Electronic 2, Pop 3, Enhance Vocals 4, Classical 5, Custom 6. The
  preset is set with `0x1d` (not `0x10`) and reads back on `0x50`; writes of
  Rock and Dirac Opteo showed up in the app. Bass is the usual
  `[enabled, level * 2]` pair on `0x4e`/`0x51`: level 3, level 5 and off were
  each written and checked against the app.
- **Help wanted:** touch controls.

## Nothing Ear (open) — `B174`

- **Bluetooth name:** `Nothing Ear (open)`
- **Firmware seen:** 1.0.1.28
- **Reported by:** [@hectorsq](https://github.com/hectorsq) in
  [#3](https://github.com/Pinta365/omarchy-nothing-control/issues/3).
- **Notes:** open-ear, so there is no noise control; the device reports none.
  Some retail listings give this model as `B182`.
- **Help wanted:** equaliser presets. BudsLink lists the standard Nothing set
  (balanced 0, voice 1, more treble 2, more bass 3, custom 5), unconfirmed.
  Run `./tools/map-device.sh` and map the presets.

## Nothing Ear — `B171`

- **Bluetooth name:** `Nothing Ear` (the 2024 model, with no suffix)
- **Firmware seen:** 1.0.1.52
- **Reported by:** [@martiinezz](https://github.com/martiinezz) in
  [#5](https://github.com/Pinta365/omarchy-nothing-control/issues/5).
- **Confirmed:** equaliser preset ids, read back against the Nothing X app
  with `./tools/map-device.sh`: Balanced 0, Voice 1, More treble 2, More bass 3,
  Custom 5. There is no Dirac Opteo preset. Switching presets from the plugin
  shows the same preset in Nothing X. Bass off and levels 1–5 set in Nothing X
  and read back on `0x4e`: the same `[enabled, level * 2]` pair as Ear (a).
- **Help wanted:** touch controls. Setting bass from the plugin has not been
  checked against the app yet either; a quick look would settle it.
