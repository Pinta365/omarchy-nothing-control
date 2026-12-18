var LEVEL_UNKNOWN = -1

var GLYPH_CHECK = "\u{F012C}"

var CYCLE_MODES = ["off", "transparency", "high"]

var ANC_MODES = [
  { key: "off", label: "Off" },
  { key: "transparency", label: "Transparency" },
  { key: "adaptive", label: "Adaptive" },
  { key: "low", label: "Low" },
  { key: "mid", label: "Medium" },
  { key: "high", label: "High" }
]

var EQ_PRESETS = [
  { key: "balanced", label: "Balanced" },
  { key: "more_bass", label: "More bass" },
  { key: "more_treble", label: "More treble" },
  { key: "voice", label: "Voice" },
  { key: "dirac", label: "Dirac Opteo" },
  { key: "custom", label: "Custom" }
]

var GESTURE_SIDES = [
  { key: "left", label: "Left" },
  { key: "right", label: "Right" }
]

var GESTURES = [
  { key: "double_tap", label: "Double tap" },
  { key: "triple_tap", label: "Triple tap" },
  { key: "tap_and_hold", label: "Tap and hold" },
  { key: "double_tap_and_hold", label: "Double tap and hold" }
]

// Labels follow the Nothing X app. The noise_* cycles are one shared setting
// for both buds; the helper writes them to both.
var GESTURE_ACTIONS = [
  { key: "play_pause", label: "Play/pause" },
  { key: "skip_forward", label: "Skip forward" },
  { key: "skip_back", label: "Skip back" },
  { key: "volume_up", label: "Volume up" },
  { key: "volume_down", label: "Volume down" },
  { key: "noise_control", label: "ANC, transparency, off" },
  { key: "noise_anc_transparency", label: "ANC, transparency" },
  { key: "noise_anc_off", label: "ANC, off" },
  { key: "noise_transparency_off", label: "Transparency, off" },
  { key: "voice_assistant", label: "Voice assistant" },
  { key: "none", label: "No action" }
]

var BATTERY_ROWS = [
  { key: "left", label: "Left" },
  { key: "right", label: "Right" },
  { key: "case", label: "Case" }
]

function defaultPod() {
  return { level: LEVEL_UNKNOWN, charging: false, available: false, stale: false }
}

var TOGGLE_ROWS = [
  { key: "bass", label: "Bass enhance", caption: "Lifts the low end" },
  { key: "latency", label: "Low latency", caption: "Lower delay, shorter battery life" },
  { key: "inEar", label: "Wear detection", caption: "Pause when you take a bud out" }
]

var BASS_MIN_LEVEL = 1
var BASS_MAX_LEVEL = 5
var BASS_DEFAULT_LEVEL = 3

function defaultStatus() {
  return {
    ok: false,
    address: "",
    name: "",
    connected: false,
    paired: false,
    protocol: false,
    aggregateBattery: LEVEL_UNKNOWN,
    serial: "",
    firmware: "",
    battery: {},
    anc: { mode: "", level: null, available: false },
    eq: { preset: "", presets: [], presetLabels: {}, available: false },
    bass: { enabled: false, level: null, available: false },
    model: { base: "unknown", name: "", known: false, support: "unknown" },
    latency: { enabled: false, available: false },
    inEar: { enabled: false, available: false },
    gestures: defaultGestures(),
    error: "",
    errorCode: ""
  }
}

function normalizePod(raw) {
  var pod = defaultPod()
  if (!raw || typeof raw !== "object") return pod
  var level = raw.level
  pod.level = typeof level === "number" && isFinite(level) ? level : LEVEL_UNKNOWN
  pod.available = raw.available === true && pod.level !== LEVEL_UNKNOWN
  pod.stale = raw.stale === true
  pod.charging = raw.charging === true && !pod.stale
  return pod
}

function parseStatus(raw) {
  var text = String(raw || "").trim()
  if (text === "") return defaultStatus()

  var parsed
  try {
    parsed = JSON.parse(text)
  } catch (e) {
    var failed = defaultStatus()
    failed.error = "Could not read the helper output"
    failed.errorCode = "parse"
    return failed
  }
  if (!parsed || typeof parsed !== "object") return defaultStatus()

  var status = defaultStatus()
  status.ok = parsed.ok === true
  status.address = String(parsed.address || "")
  status.name = String(parsed.name || "")
  status.connected = parsed.connected === true
  status.paired = parsed.paired === true
  status.protocol = parsed.protocol === true
  status.serial = String(parsed.serial || "")
  status.firmware = String(parsed.firmware || "")
  status.error = elideError(parsed.error)
  status.errorCode = String(parsed.errorCode || "")

  var aggregate = parsed.aggregateBattery
  status.aggregateBattery =
    typeof aggregate === "number" && aggregate >= 0 ? aggregate : LEVEL_UNKNOWN

  var battery = parsed.battery && typeof parsed.battery === "object" ? parsed.battery : {}
  for (var i = 0; i < BATTERY_ROWS.length; i++) {
    var key = BATTERY_ROWS[i].key
    status.battery[key] = normalizePod(battery[key])
  }

  var anc = parsed.anc && typeof parsed.anc === "object" ? parsed.anc : {}
  status.anc = {
    mode: isKnownAncMode(anc.mode) ? anc.mode : "",
    level: typeof anc.level === "number" ? anc.level : null,
    available: anc.available === true
  }

  var eq = parsed.eq && typeof parsed.eq === "object" ? parsed.eq : {}
  status.eq = {
    preset: normalizeEqPresets([eq.preset])[0] || "",
    presets: normalizeEqPresets(eq.presets),
    presetLabels: normalizeEqLabels(eq.presetLabels, normalizeEqPresets(eq.presets)),
    available: eq.available === true
  }

  var bass = parsed.bass && typeof parsed.bass === "object" ? parsed.bass : {}
  status.bass = {
    enabled: bass.enabled === true,
    level: typeof bass.level === "number" ? bass.level : null,
    available: bass.available === true
  }
  var model = parsed.model && typeof parsed.model === "object" ? parsed.model : {}
  status.model = {
    base: String(model.base || "unknown"),
    name: String(model.name || ""),
    known: model.known === true,
    support: ["unknown", "identified", "verified"].includes(String(model.support))
      ? String(model.support) : "unknown"
  }
  status.latency = normalizeToggle(parsed.latency)
  status.inEar = normalizeToggle(parsed.inEar)
  status.gestures = normalizeGestures(parsed.gestures)
  return status
}

function defaultGestures() {
  return { left: {}, right: {}, options: {}, available: false }
}

function findByKey(list, key) {
  for (var i = 0; i < list.length; i++) {
    if (list[i].key === key) return list[i]
  }
  return null
}

// Only gestures and actions this file can label survive, so a newer helper
// cannot put an unlabelled chip in the panel.
function normalizeGestures(raw) {
  var out = defaultGestures()
  if (!raw || typeof raw !== "object") return out
  var options = raw.options && typeof raw.options === "object" ? raw.options : {}
  for (var i = 0; i < GESTURES.length; i++) {
    var gesture = GESTURES[i].key
    var offered = Array.isArray(options[gesture]) ? options[gesture] : []
    var known = []
    for (var j = 0; j < offered.length; j++) {
      if (findByKey(GESTURE_ACTIONS, offered[j]) && known.indexOf(offered[j]) === -1) {
        known.push(offered[j])
      }
    }
    if (known.length > 0) out.options[gesture] = known
  }
  for (var k = 0; k < GESTURE_SIDES.length; k++) {
    var side = GESTURE_SIDES[k].key
    var current = raw[side] && typeof raw[side] === "object" ? raw[side] : {}
    for (var gestureKey in out.options) {
      var action = current[gestureKey]
      if (typeof action === "string" && findByKey(GESTURE_ACTIONS, action)) {
        out[side][gestureKey] = action
      }
    }
  }
  out.available = raw.available === true && Object.keys(out.options).length > 0
  return out
}

// One entry per gesture the device offers, in a fixed order, each with its
// labelled options: the rows the panel draws and the cursor walks.
function gestureRows(status) {
  var gestures = status && status.gestures ? status.gestures : defaultGestures()
  if (!gestures.available) return []
  var out = []
  for (var i = 0; i < GESTURES.length; i++) {
    var offered = gestures.options[GESTURES[i].key]
    if (!offered) continue
    var options = []
    for (var j = 0; j < offered.length; j++) {
      options.push({ key: offered[j], label: findByKey(GESTURE_ACTIONS, offered[j]).label })
    }
    out.push({ key: GESTURES[i].key, label: GESTURES[i].label, options: options })
  }
  return out
}

function isSharedGestureAction(action) {
  return String(action).indexOf("noise_") === 0
}

// What the device reports for the gesture a pending write targets, in the
// write's own `side:gesture:action` shape so it can settle against it.
function gestureSelection(status, pending) {
  var parts = String(pending || "").split(":")
  if (parts.length !== 3) return ""
  var gestures = status && status.gestures ? status.gestures : defaultGestures()
  var side = gestures[parts[0]] || {}
  var action = side[parts[1]]
  return action ? parts[0] + ":" + parts[1] + ":" + action : ""
}

function normalizeToggle(raw) {
  if (!raw || typeof raw !== "object") return { enabled: false, available: false }
  return { enabled: raw.enabled === true, available: raw.available === true }
}

function toggleRows(status) {
  var rows = []
  for (var i = 0; i < TOGGLE_ROWS.length; i++) {
    var row = TOGGLE_ROWS[i]
    var state = status ? status[row.key] : null
    if (!state || !state.available) continue
    rows.push({ key: row.key, label: row.label, caption: row.caption, enabled: state.enabled })
  }
  return rows
}

function isKnownAncMode(mode) {
  for (var i = 0; i < ANC_MODES.length; i++) {
    if (ANC_MODES[i].key === mode) return true
  }
  return false
}

function isKnownEqPreset(preset) {
  for (var i = 0; i < EQ_PRESETS.length; i++) {
    if (EQ_PRESETS[i].key === preset) return true
  }
  return false
}

// Unrecognised names are kept -- a device can have presets we have never seen
// -- but the shape is checked: the name is both a table key and a label.
function normalizeEqPresets(presets) {
  var out = []
  if (!Array.isArray(presets)) return out
  for (var i = 0; i < presets.length; i++) {
    var name = presets[i]
    if (typeof name !== "string" || !/^[a-z0-9_]{1,32}$/.test(name)) continue
    if (name !== "unknown" && out.indexOf(name) === -1) out.push(name)
  }
  return out
}

// Rendered text from a hand-editable file, so it is checked and capped.
function normalizeEqLabels(labels, presets) {
  var out = {}
  if (!labels || typeof labels !== "object") return out
  for (var i = 0; i < presets.length; i++) {
    var text = labels[presets[i]]
    if (typeof text !== "string") continue
    text = text.replace(/\s+/g, " ").trim().slice(0, 32)
    if (text !== "") out[presets[i]] = text
  }
  return out
}

// Ours first, in the order the panel lists them, then any the device named.
function eqPresetsFor(status) {
  var eq = status && status.eq ? status.eq : null
  if (!eq || !eq.presets) return []
  var labels = eq.presetLabels || {}
  var out = []
  for (var i = 0; i < EQ_PRESETS.length; i++) {
    var known = EQ_PRESETS[i]
    if (eq.presets.indexOf(known.key) !== -1) {
      out.push({ key: known.key, label: labels[known.key] || known.label })
    }
  }
  for (var j = 0; j < eq.presets.length; j++) {
    var name = eq.presets[j]
    if (!isKnownEqPreset(name)) {
      out.push({ key: name, label: labels[name] || eqLabel(name) })
    }
  }
  return out
}

function ancLabel(mode) {
  for (var i = 0; i < ANC_MODES.length; i++) {
    if (ANC_MODES[i].key === mode) return ANC_MODES[i].label
  }
  return "Unknown"
}

function eqLabel(preset) {
  for (var i = 0; i < EQ_PRESETS.length; i++) {
    if (EQ_PRESETS[i].key === preset) return EQ_PRESETS[i].label
  }
  var text = String(preset || "").replace(/_/g, " ").trim()
  if (text === "") return "Unknown"
  return text.charAt(0).toUpperCase() + text.slice(1)
}

function nextAncMode(current) {
  var index = CYCLE_MODES.indexOf(current)
  return CYCLE_MODES[(index + 1) % CYCLE_MODES.length]
}

function levelText(level) {
  return level === LEVEL_UNKNOWN || level === null ? "--" : String(level) + "%"
}

function levelFraction(level) {
  if (level === LEVEL_UNKNOWN || level === null) return 0
  return Math.max(0, Math.min(100, level)) / 100
}

function podMeta(pod) {
  if (!pod || !pod.available) return ""
  if (pod.charging) return "Charging"
  if (pod.stale) return "Last seen"
  return ""
}

function isLow(pod, threshold) {
  if (!pod || !pod.available || pod.charging) return false
  return pod.level !== LEVEL_UNKNOWN && pod.level <= threshold
}

function batteryRows(status) {
  var rows = []
  for (var i = 0; i < BATTERY_ROWS.length; i++) {
    var row = BATTERY_ROWS[i]
    rows.push({
      key: row.key,
      label: row.label,
      pod: (status && status.battery && status.battery[row.key]) || defaultPod()
    })
  }
  return rows
}

function lowestLevel(status) {
  // Only the earbuds count. The case is charging them, so folding it in would
  // make the bar read empty every time the buds are put away full.
  var lowest = LEVEL_UNKNOWN
  var keys = ["left", "right"]
  for (var i = 0; i < keys.length; i++) {
    var pod = status && status.battery ? status.battery[keys[i]] : null
    if (!pod || !pod.available || pod.level === LEVEL_UNKNOWN) continue
    if (lowest === LEVEL_UNKNOWN || pod.level < lowest) lowest = pod.level
  }
  if (lowest === LEVEL_UNKNOWN && status && status.aggregateBattery >= 0) {
    return status.aggregateBattery
  }
  return lowest
}

function elideError(text) {
  var value = String(text || "").replace(/\s+/g, " ").trim()
  return value.length > 140 ? value.slice(0, 139) + "…" : value
}

// Low-battery latch.
//
// Pure so the hysteresis is testable: a level sitting on the threshold must
// not produce a notification on every refresh. Trips once at or below the
// threshold, and only re-arms once the level recovers past a margin or the
// pod goes on charge.
function lowBatteryDecision(pod, threshold, resetMargin, notified) {
  var quiet = { notify: false, notified: notified }
  if (!pod || !pod.available || pod.level === LEVEL_UNKNOWN) return quiet
  if (pod.stale) return quiet
  if (pod.charging) return { notify: false, notified: false }
  if (pod.level <= threshold) {
    return notified ? quiet : { notify: true, notified: true }
  }
  if (pod.level >= threshold + resetMargin) return { notify: false, notified: false }
  return quiet
}


// Which bass row is selected. A half-step level the panel cannot express
// matches nothing, which shows as no selection rather than a wrong one.
function bassSelection(status) {
  if (!status || !status.bass || !status.bass.available) return ""
  if (!status.bass.enabled) return "off"
  if (status.bass.level === null) return ""
  return String(status.bass.level)
}


// The level to show on the slider, and the one to restore when bass is
// switched back on. A device reporting 0 has no useful level to go back to,
// so the default stands in.
function bassLevelOf(status) {
  var level = status && status.bass ? status.bass.level : null
  if (typeof level !== "number" || level < BASS_MIN_LEVEL) return BASS_DEFAULT_LEVEL
  return Math.min(BASS_MAX_LEVEL, level)
}

// Slider positions are whole steps even though the wire allows halves, so a
// value read back from the device is snapped before it is shown.
function clampBassLevel(level) {
  var n = Math.round(level)
  if (!isFinite(n) || n < BASS_MIN_LEVEL) return BASS_MIN_LEVEL
  return n > BASS_MAX_LEVEL ? BASS_MAX_LEVEL : n
}
