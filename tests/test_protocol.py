"""Protocol tests for the Nothing Ear helper.

Standard library only, matching the helper itself:
    /usr/bin/python3 -m unittest discover -s tests -v
"""

import os
import re
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "helper"))

import nothing_ear as ne

EAR_A = ne.MODELS[0]


class Crc(unittest.TestCase):
  def test_check_vector(self):
    # 0x4B37 is the published check value for CRC-16/MODBUS. The reference
    # implementations name this "ARC", which inits to 0x0000 and would give a
    # different answer; this pins the parameters that actually work.
    self.assertEqual(ne.crc16(b"123456789"), 0x4B37)


class Frames(unittest.TestCase):
  # Captured from real hardware: what is sent when ANC goes to transparency.
  CAPTURED = bytes.fromhex("556001 0ff0 0300 cb 010700 c5af".replace(" ", ""))

  def test_encoder_reproduces_a_real_packet(self):
    built = ne.build_frame(
      ne.CMD_ANC_SET, ne.DIR_SET,
      bytes([1, ne.ANC_MODES["transparency"], 0]), seq=0xCB)
    self.assertEqual(built, self.CAPTURED)

  def test_decoder_reads_a_real_packet(self):
    parser = ne.FrameParser()
    parser.feed(self.CAPTURED)
    frame = next(iter(parser.frames()))
    self.assertEqual(frame.opcode, ne.CMD_ANC_SET)
    self.assertEqual(frame.direction, ne.DIR_SET)
    self.assertEqual(frame.seq, 0xCB)
    self.assertEqual(frame.payload, bytes([1, 7, 0]))

  def test_resyncs_past_leading_garbage(self):
    parser = ne.FrameParser()
    parser.feed(b"\x00\xff junk " + self.CAPTURED)
    self.assertEqual(len(list(parser.frames())), 1)

  def test_waits_for_a_split_frame(self):
    parser = ne.FrameParser()
    parser.feed(self.CAPTURED[:5])
    self.assertEqual(list(parser.frames()), [])
    parser.feed(self.CAPTURED[5:])
    self.assertEqual(len(list(parser.frames())), 1)

  def test_drops_a_corrupted_frame(self):
    bad = bytearray(self.CAPTURED)
    bad[-1] ^= 0xFF
    parser = ne.FrameParser()
    parser.feed(bytes(bad))
    self.assertEqual(list(parser.frames()), [])

  def test_event_frame_has_no_crc(self):
    # Pushed frames use control word 0x0100, so bit 0x20 is clear and there is
    # no CRC trailer. Assuming one would mis-frame these and desync the stream.
    import struct
    payload = bytes([1, 7, 0])
    raw = struct.pack("<BHHH", ne.SOF, 0x0100,
                      ne.EVENT_ANC | (ne.DIR_EVENT << 8), len(payload))
    raw += bytes([0]) + payload
    parser = ne.FrameParser()
    parser.feed(raw)
    frames = list(parser.frames())
    self.assertEqual(len(frames), 1)
    self.assertEqual(frames[0].direction, ne.DIR_EVENT)
    self.assertEqual(ne.parse_anc(frames[0].payload)["mode"], "transparency")

  def test_control_word_declares_a_tws_headset(self):
    # 0x0160 is not arbitrary: device type 1 in 0x0F00, sequenced, CRC present.
    self.assertEqual((ne.CTRL_WITH_CRC & ne.CTRL_DEVICE_TYPE_MASK) >> 8, 1)
    self.assertTrue(ne.CTRL_WITH_CRC & ne.CRC_PRESENT_BIT)

  def test_buffer_is_bounded(self):
    parser = ne.FrameParser()
    parser.feed(b"\x00" * (ne.MAX_FRAME_BUFFER * 3))
    self.assertLessEqual(len(parser._buf), ne.MAX_FRAME_BUFFER)


class Battery(unittest.TestCase):
  def test_components_and_charging_bit(self):
    got = ne.parse_battery(bytes([3, 2, 90, 3, 85 | 0x80, 4, 60]))
    self.assertEqual(got["left"]["level"], 90)
    self.assertFalse(got["left"]["charging"])
    self.assertEqual(got["right"]["level"], 85)
    self.assertTrue(got["right"]["charging"])
    self.assertEqual(got["case"]["level"], 60)

  def test_shared_component_fills_both_buds(self):
    got = ne.parse_battery(bytes([1, 1, 77]))
    self.assertEqual(got["left"]["level"], 77)
    self.assertEqual(got["right"]["level"], 77)

  def test_absent_case_is_simply_missing(self):
    self.assertNotIn("case", ne.parse_battery(bytes([2, 2, 90, 3, 90])))

  def test_empty(self):
    self.assertEqual(ne.parse_battery(b""), {})


class Anc(unittest.TestCase):
  def test_mode_and_level_are_separate_axes(self):
    got = ne.parse_anc(bytes([1, 7, 0, 2, 3, 0]))
    self.assertEqual(got["mode"], "transparency")
    self.assertEqual(got["level"], 3)

  def test_off_is_a_mode_not_a_zero_level(self):
    got = ne.parse_anc(bytes([1, 5, 0]))
    self.assertEqual(got["mode"], "off")
    self.assertIsNone(got["level"])

  def test_six_is_not_a_mode(self):
    # The wire enum skips 6; it must not resolve to a neighbour.
    self.assertEqual(ne.parse_anc(bytes([1, 6, 0]))["mode"], "unknown")

  def test_empty_is_unavailable(self):
    self.assertFalse(ne.parse_anc(b"")["available"])


class Eq(unittest.TestCase):
  def test_presets(self):
    # Ids verified against the vendor app for B162. Getting these wrong is
    # invisible in a round trip: you read back the number you wrote.
    self.assertEqual(ne.parse_eq(bytes([0]), EAR_A)["preset"], "balanced")
    self.assertEqual(ne.parse_eq(bytes([1]), EAR_A)["preset"], "voice")
    self.assertEqual(ne.parse_eq(bytes([2]), EAR_A)["preset"], "more_treble")
    self.assertEqual(ne.parse_eq(bytes([3]), EAR_A)["preset"], "more_bass")
    self.assertEqual(ne.parse_eq(bytes([5]), EAR_A)["preset"], "custom")

  def test_id_four_is_dirac_not_custom(self):
    # Confirmed in the vendor app. Mapping 4 to "custom" would apply Dirac
    # Opteo instead of the user's custom curve.
    self.assertEqual(ne.parse_eq(bytes([4]), EAR_A)["preset"], "dirac")
    self.assertEqual(ne.parse_eq(bytes([5]), EAR_A)["preset"], "custom")

  def test_empty_is_unavailable(self):
    self.assertFalse(ne.parse_eq(b"", EAR_A)["available"])


class EqWireId(unittest.TestCase):
  def test_names_resolve_through_the_map(self):
    self.assertEqual(ne.eq_wire_id("more_bass", EAR_A), 3)
    self.assertEqual(ne.eq_wire_id("voice", EAR_A), 1)

  def test_raw_ids_bypass_the_map(self):
    # The point of raw ids: verify the map without using the map.
    self.assertEqual(ne.eq_wire_id("3", EAR_A), 3)
    self.assertEqual(ne.eq_wire_id("0", EAR_A), 0)

  def test_rejects_nonsense(self):
    self.assertRaises(ValueError, ne.eq_wire_id, "bassy", EAR_A)
    self.assertRaises(ValueError, ne.eq_wire_id, "999", EAR_A)


class ModelDetection(unittest.TestCase):
  def test_ear_a_is_recognised_by_bluetooth_name(self):
    self.assertEqual(ne.resolve_model("Nothing Ear (a)")["base"], "B162")
    self.assertEqual(ne.resolve_model("anders nothing ear (a)")["base"], "B162")

  def test_other_devices_fall_back_to_unknown(self):
    # CMF uses a different preset set entirely, so guessing would mislabel it.
    for name in ("CMF Buds 3", "Nothing Ear (3)", "", None):
      self.assertEqual(ne.resolve_model(name)["base"], "unknown")

  def test_identified_models_resolve_with_their_channel(self):
    # Name -> (base, channel). CMF Buds 2 answers on 16, not 15.
    for name, base, channel in (("CMF Buds 2", "B179", 16),
                                ("Nothing Ear (open)", "B174", 15),
                                ("Nothing Ear", "B171", 15)):
      model = ne.resolve_model(name)
      self.assertEqual(model["base"], base, msg=name)
      self.assertEqual(model["channel"], channel, msg=name)

  def test_identified_models_carry_only_what_was_confirmed(self):
    # Battery, noise control, latency and wear detection are assumed; the
    # equaliser, bass and gestures stay off until they are confirmed.
    for base in ("B179", "B174", "B171"):
      model = next(m for m in ne.MODELS if m["base"] == base)
      self.assertEqual(ne.support_state(model), "identified", msg=base)
      if base == "B174":
        self.assertNotIn("eq", model, msg=base)
        self.assertNotIn("bass_max", model, msg=base)
      self.assertNotIn("gestures", model, msg=base)

  def test_nothing_ear_equaliser_matches_issue_5(self):
    # Read back against the Nothing X app in issue #5. No Dirac preset.
    model = ne.resolve_model("Nothing Ear")
    self.assertEqual(model["eq"], {"balanced": 0, "voice": 1, "more_treble": 2,
                                   "more_bass": 3, "custom": 5})

  def test_nothing_ear_bass_matches_issue_5(self):
    # Set in the Nothing X app and read back on 0x4e in issue #5.
    model = ne.resolve_model("Nothing Ear")
    self.assertEqual(model["bass_max"], 5)
    off = ne.parse_bass(bytes.fromhex("0002"))
    self.assertFalse(off["enabled"])
    self.assertEqual(off["level"], 1.0)
    for level, raw in ((1, "0102"), (2, "0104"), (3, "0106"), (4, "0108"), (5, "010a")):
      got = ne.parse_bass(bytes.fromhex(raw))
      self.assertTrue(got["enabled"], msg=raw)
      self.assertEqual(got["level"], float(level), msg=raw)
      self.assertEqual(ne.bass_wire_level(str(level)), bytes.fromhex(raw)[1], msg=raw)

  def test_cmf_buds_2_equaliser_and_bass_match_issue_2(self):
    # Preset ids read back against the app, and the 0x1d write and bass
    # writes checked against it, in issue #2.
    model = ne.resolve_model("CMF Buds 2")
    self.assertEqual(model["eq"], {"dirac": 0, "rock": 1, "electronic": 2, "pop": 3,
                                   "enhance_vocals": 4, "classical": 5, "custom": 6})
    self.assertEqual(ne.eq_get_opcode(model), 0x50)
    self.assertEqual(ne.eq_set_opcode(model), 0x1D)
    self.assertEqual(model["bass_max"], 5)
    self.assertEqual(ne.parse_eq(bytes([1]), model)["preset"], "rock")

  def test_other_models_keep_the_default_equaliser_opcodes(self):
    for name in ("Nothing Ear (a)", "Nothing Ear", "Something else"):
      model = ne.resolve_model(name)
      self.assertEqual(ne.eq_get_opcode(model), ne.CMD_EQ_GET, msg=name)
      self.assertEqual(ne.eq_set_opcode(model), ne.CMD_EQ_SET, msg=name)

  def test_anchored_patterns_do_not_borrow_a_neighbour(self):
    # resolve_model uses re.search on the lowercased name, so the anchors are
    # what keep an exact name mapping while a sibling falls through.
    for name, base in (("CMF Buds 2 Plus", "unknown"),
                       ("CMF Buds 2a", "unknown"),
                       ("CMF Buds Pro 2", "B172"),
                       ("Nothing Ear (a)", "B162"),
                       ("Nothing Ear (1)", "unknown"),
                       ("Nothing Ear (2)", "unknown"),
                       ("Nothing Ear (open)", "B174")):
      self.assertEqual(ne.resolve_model(name)["base"], base, msg=name)

  def test_support_states_distinguish_unknown_and_incomplete_models(self):
    self.assertEqual(ne.support_state(ne.UNKNOWN_MODEL), "unknown")
    self.assertEqual(ne.support_state({"base": "B999"}), "identified")
    self.assertEqual(ne.support_state({"base": "B999", "support": "verified"}),
                     "verified")

  def test_unknown_model_refuses_preset_names(self):
    self.assertRaises(ValueError, ne.eq_wire_id, "more_bass", ne.UNKNOWN_MODEL)

  def test_unknown_model_still_allows_raw_ids(self):
    # Raw ids are how a new model gets mapped in the first place.
    self.assertEqual(ne.eq_wire_id("3", ne.UNKNOWN_MODEL), 3)

  def test_unknown_model_reports_no_preset_names(self):
    self.assertEqual(ne.parse_eq(bytes([3]), ne.UNKNOWN_MODEL)["preset"], "unknown")
    self.assertEqual(ne.parse_eq(bytes([3]), ne.UNKNOWN_MODEL)["raw"], 3)

  def test_a_reading_carries_the_presets_the_model_maps(self):
    self.assertEqual(ne.parse_eq(bytes([3]), EAR_A)["presets"],
                     ["balanced", "custom", "dirac", "more_bass",
                      "more_treble", "voice"])
    self.assertEqual(ne.parse_eq(bytes([3]), {"eq": {"balanced": 0, "more_bass": 3}})["presets"],
                     ["balanced", "more_bass"])
    self.assertEqual(ne.parse_eq(bytes([3]), ne.UNKNOWN_MODEL)["presets"], [])


class StandardPresets(unittest.TestCase):
  def test_the_offered_names_match_the_ones_the_panel_renders(self):
    """Two files, one list: a preset added to only one would map but not show."""
    model_js = os.path.join(os.path.dirname(__file__), "..", "Model.js")
    with open(model_js, encoding="utf-8") as stream:
      block = re.search(r"var EQ_PRESETS = \[(.*?)\]", stream.read(), re.S).group(1)
    rendered = re.findall(r'key:\s*"([^"]+)",\s*label:\s*"([^"]+)"', block)
    self.assertEqual(rendered, [list(p) and tuple(p) for p in ne.STANDARD_PRESETS])


class LocalModelOverlay(unittest.TestCase):
  """A bad entry must be skipped, not raised: resolve_model runs on every
  command, so a traceback takes the whole panel dark."""

  def overlay(self, contents):
    directory = tempfile.mkdtemp()
    self.addCleanup(shutil.rmtree, directory, True)
    with open(os.path.join(directory, "models.local.json"), "w",
              encoding="utf-8") as stream:
      stream.write(contents)
    original_file, original_models = ne.__file__, ne.MODELS
    self.addCleanup(setattr, ne, "MODELS", original_models)
    self.addCleanup(setattr, ne, "__file__", original_file)
    ne.__file__ = os.path.join(directory, "nothing_ear.py")
    ne.MODELS = ne.load_local_models(original_models)

  def test_a_confirmed_mapping_is_overlaid(self):
    self.overlay('[{"base": "local:cmf buds 2", "name": "CMF Buds 2",'
                 ' "pattern": "^cmf buds 2$", "channel": 15,'
                 ' "support": "identified", "eq": {"balanced": 0}}]')
    found = ne.resolve_model("CMF Buds 2")
    self.assertEqual(found["eq"], {"balanced": 0})
    self.assertEqual(ne.support_state(found), "identified")

  def test_malformed_entries_are_skipped_rather_than_raised(self):
    for contents in ('[{"base": "B999", "eq": {}}]',
                     '[{"base": "B998", "pattern": "cmf buds ((2"}]',
                     '[{"base": "B997", "pattern": null}]',
                     '[{"pattern": "^cmf buds 3$"}]',
                     '[["not", "a", "dict"]]',
                     '{"base": "B995"}',
                     'not json at all'):
      self.overlay(contents)
      self.assertEqual(ne.resolve_model("CMF Buds 3")["base"], "unknown",
                       msg=contents)
      self.assertEqual(ne.resolve_model("Nothing Ear (a)")["base"], "B162",
                       msg=contents)

  def test_an_overlay_merges_into_a_shipped_model(self):
    self.overlay('[{"base": "B162", "eq": {"balanced": 0}}]')
    found = ne.resolve_model("Nothing Ear (a)")
    self.assertEqual(found["eq"], {"balanced": 0})
    self.assertEqual(found["bass_max"], 5)


  def test_an_opcode_that_is_not_a_byte_is_dropped(self):
    self.overlay('[{"base": "B162", "eq_get": "0x50", "eq_set": 300},'
                 ' {"base": "B171", "eq_get": true, "eq_set": 29}]')
    ear_a = ne.resolve_model("Nothing Ear (a)")
    self.assertEqual(ne.eq_get_opcode(ear_a), ne.CMD_EQ_GET)
    self.assertEqual(ne.eq_set_opcode(ear_a), ne.CMD_EQ_SET)
    ear = ne.resolve_model("Nothing Ear")
    self.assertEqual(ne.eq_get_opcode(ear), ne.CMD_EQ_GET)
    self.assertEqual(ne.eq_set_opcode(ear), 0x1D)


class DeviceSelection(unittest.TestCase):
  LISTING = ("Device AA:AA:AA:AA:AA:01 CMF Headphone Pro\n"
             "Device AA:AA:AA:AA:AA:02 Some Speaker\n"
             "Device AA:AA:AA:AA:AA:03 CMF Buds 2\n"
             "Not a device line\n")

  def test_candidates_keep_only_nothing_and_cmf_names(self):
    self.assertEqual(ne.device_candidates(self.LISTING),
                     [("AA:AA:AA:AA:AA:01", "CMF Headphone Pro"),
                      ("AA:AA:AA:AA:AA:03", "CMF Buds 2")])

  def test_a_connected_device_wins_over_listing_order(self):
    # Issue #2: CMF Headphone Pro listed first, the connected Buds 2 second.
    candidates = ne.device_candidates(self.LISTING)
    self.assertEqual(ne.pick_device(candidates, lambda a: a.endswith("03")),
                     "AA:AA:AA:AA:AA:03")
    self.assertEqual(ne.pick_device(candidates, lambda a: a.endswith("01")),
                     "AA:AA:AA:AA:AA:01")

  def test_with_none_connected_a_recognised_model_wins(self):
    candidates = ne.device_candidates(self.LISTING)
    self.assertEqual(ne.pick_device(candidates, lambda a: False), "AA:AA:AA:AA:AA:03")

  def test_nothing_to_pick_from(self):
    self.assertEqual(ne.pick_device([], lambda a: True), "")


class Bass(unittest.TestCase):
  def test_level_is_carried_at_double(self):
    got = ne.parse_bass(bytes([1, 6]))
    self.assertTrue(got["enabled"])
    self.assertEqual(got["level"], 3.0)

  def test_disabled_keeps_its_level(self):
    got = ne.parse_bass(bytes([0, 6]))
    self.assertFalse(got["enabled"])
    self.assertEqual(got["level"], 3.0)

  def test_one_byte_payload_is_not_a_level(self):
    # Reading payload[-1] of a short reply as the level is the bug that wrote
    # a malformed frame to real hardware. Too short means unavailable.
    self.assertFalse(ne.parse_bass(bytes([6]))["available"])

  def test_wire_level_doubles_and_validates(self):
    self.assertEqual(ne.bass_wire_level("3"), 6)
    self.assertEqual(ne.bass_wire_level("5"), 10)
    self.assertIsNone(ne.bass_wire_level("off"))
    self.assertRaises(ValueError, ne.bass_wire_level, "6")
    self.assertRaises(ValueError, ne.bass_wire_level, "-1")


class Latency(unittest.TestCase):
  def test_off_is_two_not_zero(self):
    self.assertTrue(ne.parse_latency(bytes([1]))["enabled"])
    self.assertFalse(ne.parse_latency(bytes([2]))["enabled"])

  def test_empty_is_unavailable(self):
    self.assertFalse(ne.parse_latency(b"")["available"])


class ToggleBlock(unittest.TestCase):
  # Read from the device: a count byte then that many (key, value) pairs.
  REAL = bytes.fromhex("09" "0101" "0201" "0701" "0901" "0a01" "0b00" "0e01" "1201" "1501")

  def test_parses_every_pair(self):
    flags = ne.parse_toggle_block(self.REAL)
    self.assertEqual(len(flags), 9)
    self.assertEqual(flags[0x01], 1)
    self.assertEqual(flags[0x0B], 0)

  def test_in_ear_reads_its_key_not_an_offset(self):
    self.assertTrue(ne.parse_in_ear(self.REAL)["enabled"])

  def test_in_ear_is_unavailable_when_its_key_is_absent(self):
    self.assertFalse(ne.parse_in_ear(bytes([1, 0x02, 1]))["available"])

  def test_truncated_block_does_not_overrun(self):
    self.assertEqual(ne.parse_toggle_block(bytes([9, 1, 1])), {0x01: 1})


class Values(unittest.TestCase):
  def test_bool_value(self):
    self.assertTrue(ne.bool_value("on"))
    self.assertFalse(ne.bool_value("off"))
    self.assertRaises(ValueError, ne.bool_value, "yes")


class Redaction(unittest.TestCase):
  def test_device_info_keeps_field_shape_and_drops_values(self):
    payload = b"\x01" + b"1,4,SN000000000000\r\n2,4,C0:FF:EE:00:11:22\r\n"
    out = ne.redact(ne.CMD_DEVICE_INFO, payload)
    self.assertIn("1,4,<14 chars>", out)
    self.assertIn("2,4,<17 chars>", out)
    self.assertNotIn("SN000000000000", out)
    self.assertNotIn("C0:FF:EE:00:11:22", out)

  def test_multipoint_drops_the_peer_address_and_host_name(self):
    # Shape observed on CMF Buds 2: a 3-byte header then the list body, which
    # carries a paired peer's Bluetooth address and this host's name in ASCII.
    payload = bytes.fromhex("040101") + b"my-laptop" + bytes.fromhex("aabbccddeeff")
    out = ne.redact(ne.CMD_MULTIPOINT, payload)
    self.assertIn("04:01:01", out)
    self.assertIn(str(len(payload)), out)
    self.assertNotIn("my-laptop", out)
    # The body must not leak into the report at all, not even as hex.
    self.assertNotIn("aabbccddeeff", out.replace(":", "").lower())

  def test_multipoint_keeps_the_header_but_nothing_else(self):
    payload = bytes.fromhex("040101") + b"\x00" * 20
    self.assertEqual(ne.redact(ne.CMD_MULTIPOINT, payload),
                     "redacted; header 04:01:01; %d bytes" % len(payload))

  def test_multipoint_empty_payload_has_no_header(self):
    out = ne.redact(ne.CMD_MULTIPOINT, b"")
    self.assertNotIn("header", out)
    self.assertIn("0 bytes", out)

  def test_other_opcodes_are_left_unchanged(self):
    self.assertEqual(ne.redact(ne.CMD_ANC_GET, bytes([1, 7, 0])), "01:07:00")
    self.assertEqual(ne.redact(ne.CMD_BATTERY, b""), "(empty)")


CMF_BUDS_PRO_2 = next(model for model in ne.MODELS if model["base"] == "B172")


class PayloadCrc(unittest.TestCase):
  # Replies captured from CMF Buds Pro 2 (B172, fw 1.0.1.74). Their CRC covers
  # only the payload, not the start byte and header.
  BATTERY = bytes.fromhex("556001074005000802025a035afca0")
  GESTURES = bytes.fromhex(
    "5560011840" "3d00" "07"
    "0f"
    "02010209" "02010308" "0201070a" "02010913"
    "03010209" "03010308" "0301070a" "03010912"
    "04010102" "04010209" "04090201" "0401030b" "04090301" "0401070a" "04010a17"
    "a463")

  def test_payload_crc_frames_are_accepted(self):
    parser = ne.FrameParser()
    parser.feed(self.BATTERY)
    frames = list(parser.frames())
    self.assertEqual(len(frames), 1)
    self.assertEqual(ne.parse_battery(frames[0].payload)["left"]["level"], 90)

  def test_whole_frame_crc_still_accepted(self):
    built = ne.build_frame(ne.CMD_BATTERY, ne.DIR_RESPONSE, bytes([1, 2, 50]), seq=3)
    parser = ne.FrameParser()
    parser.feed(built)
    self.assertEqual(len(list(parser.frames())), 1)

  def test_corrupt_crc_is_still_rejected(self):
    parser = ne.FrameParser()
    parser.feed(self.BATTERY[:-1] + bytes([self.BATTERY[-1] ^ 0xFF]))
    self.assertEqual(list(parser.frames()), [])

  def test_captured_gesture_reply_parses(self):
    parser = ne.FrameParser()
    parser.feed(self.GESTURES)
    frames = list(parser.frames())
    self.assertEqual(len(frames), 1)
    got = ne.parse_gestures(frames[0].payload, CMF_BUDS_PRO_2)
    self.assertTrue(got["available"])
    self.assertEqual(got["left"], {
      "double_tap": "skip_forward", "triple_tap": "skip_back",
      "tap_and_hold": "noise_control", "double_tap_and_hold": "volume_down"})
    self.assertEqual(got["right"]["double_tap_and_hold"], "volume_up")


class Gestures(unittest.TestCase):
  def test_case_dial_records_are_skipped(self):
    got = ne.parse_gestures(bytes([2, 4, 1, 2, 9, 2, 1, 2, 2]), CMF_BUDS_PRO_2)
    self.assertEqual(got["left"], {"double_tap": "play_pause"})
    self.assertEqual(got["right"], {})

  def test_unknown_action_is_reported_not_guessed(self):
    got = ne.parse_gestures(bytes([1, 2, 1, 2, 0x63]), CMF_BUDS_PRO_2)
    self.assertEqual(got["left"]["double_tap"], "unknown")

  def test_truncated_payload_does_not_crash(self):
    got = ne.parse_gestures(bytes([3, 2, 1, 2]), CMF_BUDS_PRO_2)
    self.assertEqual(got["left"], {})

  def test_unmapped_model_offers_nothing(self):
    got = ne.parse_gestures(bytes([1, 2, 1, 2, 9]), ne.UNKNOWN_MODEL)
    self.assertFalse(got["available"])
    self.assertEqual(got["options"], {})

  def test_set_payload_for_one_bud(self):
    self.assertEqual(
      ne.gesture_records("left:double_tap:play_pause", CMF_BUDS_PRO_2),
      bytes([1, 2, 1, 2, 2]))

  def test_noise_cycle_is_written_to_both_buds(self):
    self.assertEqual(
      ne.gesture_records("right:tap_and_hold:noise_anc_off", CMF_BUDS_PRO_2),
      bytes([2, 2, 1, 7, 20, 3, 1, 7, 20]))

  def test_option_not_offered_for_that_gesture_is_rejected(self):
    self.assertRaises(ValueError, ne.gesture_records,
                      "left:double_tap:volume_up", CMF_BUDS_PRO_2)

  def test_malformed_values_are_rejected(self):
    for value in ("", "left", "left:double_tap", "middle:double_tap:play_pause",
                  "left:quad_tap:play_pause", "left:double_tap:play_pause:x"):
      self.assertRaises(ValueError, ne.gesture_records, value, CMF_BUDS_PRO_2)

  def test_unmapped_model_cannot_write(self):
    self.assertRaises(ValueError, ne.gesture_records,
                      "left:double_tap:play_pause", ne.UNKNOWN_MODEL)

  def test_cmf_buds_pro_2_resolves(self):
    self.assertEqual(ne.resolve_model("CMF Buds Pro 2")["base"], "B172")
    self.assertEqual(ne.resolve_model("CMF Buds 2 Plus")["base"], "unknown")


class ControlChannelDiscovery(unittest.TestCase):
  # AttributeLists from a ServiceSearchAttributeRequest for CONTROL_UUID,
  # asking for 0x0004 only. The two devices encode sequence lengths
  # differently (16-bit vs 8-bit), which is why both are kept.
  CMF_BUDS_PRO_2 = bytes.fromhex(  # fw 1.0.1.59, control service on 6
    "36001736001409000436000e3600031901003600051900030806")
  CMF_BUDS_2 = bytes.fromhex(  # fw 1.0.1.52, control service on 16
    "360014360011090004350c350319010035051900030810")

  def test_reads_the_rfcomm_channel_from_a_captured_record(self):
    self.assertEqual(ne.sdp_rfcomm_channel(self.CMF_BUDS_PRO_2), 6)
    self.assertEqual(ne.sdp_rfcomm_channel(self.CMF_BUDS_2), 16)

  def test_no_matching_record_gives_none(self):
    self.assertIsNone(ne.sdp_rfcomm_channel(bytes.fromhex("3500")))

  def test_a_record_without_rfcomm_gives_none(self):
    # One record whose protocol list names L2CAP and nothing else.
    self.assertIsNone(ne.sdp_rfcomm_channel(
      bytes.fromhex("350c" "350a" "090004" "3505" "3503" "190100")))

  def test_a_reply_that_is_not_a_sequence_raises_a_caught_error(self):
    with self.assertRaises(TypeError):
      ne.sdp_rfcomm_channel(bytes.fromhex("0805"))

  def test_truncated_data_raises_rather_than_misreads(self):
    with self.assertRaises(ValueError):
      ne.sdp_rfcomm_channel(self.CMF_BUDS_2[:-4])

  def test_request_asks_for_the_control_uuid_and_protocol_list(self):
    request = ne.sdp_search_request(ne.CONTROL_UUID, transaction=2)
    self.assertEqual(request[0], ne.SDP_SEARCH_ATTR_REQUEST)
    self.assertEqual(request[1:3], b"\x00\x02")
    self.assertIn(bytes.fromhex(ne.CONTROL_UUID.replace("-", "")), request)
    self.assertTrue(request.endswith(b"\x35\x03\x09\x00\x04\x00"))


class ChannelCache(unittest.TestCase):
  def setUp(self):
    self.dir = tempfile.mkdtemp()
    self.saved = os.environ.get("XDG_RUNTIME_DIR")
    os.environ["XDG_RUNTIME_DIR"] = self.dir

  def tearDown(self):
    if self.saved is None:
      os.environ.pop("XDG_RUNTIME_DIR", None)
    else:
      os.environ["XDG_RUNTIME_DIR"] = self.saved
    shutil.rmtree(self.dir)

  def test_round_trip(self):
    self.assertIsNone(ne.load_cached_channel("AA:BB:CC:DD:EE:FF"))
    ne.save_cached_channel("AA:BB:CC:DD:EE:FF", 6)
    self.assertEqual(ne.load_cached_channel("AA:BB:CC:DD:EE:FF"), 6)

  def test_garbage_is_ignored(self):
    with open(ne.channel_cache_path("AA:BB:CC:DD:EE:FF"), "w") as handle:
      handle.write("99")
    self.assertIsNone(ne.load_cached_channel("AA:BB:CC:DD:EE:FF"))


if __name__ == "__main__":
  unittest.main()
