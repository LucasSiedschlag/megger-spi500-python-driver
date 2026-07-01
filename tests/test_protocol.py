import unittest

from spi500_client.protocol import (
    CurrentTestParameters,
    build_applyi_command,
    build_current_test_sequence,
    normalize_command,
)


class ProtocolTests(unittest.TestCase):
    def test_normalize_command_appends_semicolon(self) -> None:
        self.assertEqual(normalize_command("QCFG"), "QCFG;")
        self.assertEqual(normalize_command("QCFG;"), "QCFG;")

    def test_build_applyi_command_matches_reference_log(self) -> None:
        command = build_applyi_command(
            current=500,
            duration_ms=5000,
            pre_current=0,
            pre_duration_ms=0,
            pwm=-1.0,
            trips_to_lockout=1,
            prok=0.2,
            tap=0,
            start_phase=-1.0,
            window=20,
            step_percent=0,
            reset_cycles=0,
        )
        self.assertEqual(command, "APPLYI,500,5000.000,0,0.000,-1.0000,1,0.200,0,-1.0,20,0,0;")

    def test_build_current_test_sequence_matches_500a_reference(self) -> None:
        sequence = build_current_test_sequence(
            CurrentTestParameters(
                phase=1,
                current=500,
                duration_ms=5000,
                tap=1,
                output_channel=1,
                max_current=575,
                range_from_current=575.0,
                wavedec=1,
                feedback_mode="SAMPLE",
                scrfa=50,
                pwm=-1.0,
                trips_to_lockout=1,
                prok=0.2,
                window=20,
                step_percent=0,
                reset_cycles=0,
            )
        )
        self.assertEqual(
            sequence,
            [
                "CLEAR;",
                "OTAP,1,0,P,0;",
                "CLEAR;",
                "MAXI,575;",
                "RA,FromI,575;",
                "WAVEDEC,1;",
                "CLEAR;",
                "FEEDBACK,SAMPLE;",
                "SCRFA,50;",
                "APPLYI,500,5000.000,0,0.000,-1.0000,1,0.200,0,-1.0,20,0,0;",
            ],
        )

    def test_build_current_test_sequence_uses_explicit_output_channel(self) -> None:
        sequence = build_current_test_sequence(
            CurrentTestParameters(
                phase=1,
                current=5,
                duration_ms=5000,
                tap=1,
                output_channel=3,
                booster_mode="S",
            )
        )
        self.assertEqual(sequence[1], "OTAP,3,0,S,0;")

    def test_build_current_test_sequence_includes_tripmode(self) -> None:
        sequence = build_current_test_sequence(
            CurrentTestParameters(
                phase=1,
                current=5,
                duration_ms=1000,
                tap=3,
                output_channel=3,
                booster_mode="S",
                tripmode="0,8,5",
                max_current=5.75,
                range_from_current=5.8,
                wavedec=1,
            )
        )
        self.assertEqual(
            sequence[:6],
            [
                "CLEAR;",
                "OTAP,3,0,S,0;",
                "CLEAR;",
                "TRIPMODE,0,8,5;",
                "MAXI,5.75;",
                "RA,FromI,5.8;",
            ],
        )

    def test_build_current_test_sequence_matches_short_time_reference(self) -> None:
        sequence = build_current_test_sequence(
            CurrentTestParameters(
                phase=1,
                current=7.6,
                duration_ms=726.0,
                tap=3,
                output_channel=3,
                num_boosters=0,
                booster_mode="P",
                full_sample_feedback=0,
                tripmode="0,8,5",
                max_current=11.4,
                range_from_current=11.4,
                wavedec=10,
                collect_sample_log=True,
                feedback_mode="SAMPLE",
                scrfa=50,
                pre_current=0.0,
                pre_duration_ms=100.0,
                pwm=-1.0,
                trips_to_lockout=1,
                prok=0.15,
                apply_tap=0,
                start_phase=-1.0,
                window=10,
                step_percent=1.0,
                reset_cycles=8,
            )
        )
        self.assertEqual(
            sequence,
            [
                "CLEAR;",
                "OTAP,3,0,P,0;",
                "CLEAR;",
                "TRIPMODE,0,8,5;",
                "MAXI,11.4;",
                "RA,FromI,11.4;",
                "WAVEDEC,10;",
                "QSmpl;",
                "QSmpl,next;",
                "CLEAR;",
                "FEEDBACK,SAMPLE;",
                "SCRFA,50;",
                "APPLYI,7.6,726.000,0,100.000,-1.0000,1,0.150,0,-1.0,10,1,8;",
            ],
        )


if __name__ == "__main__":
    unittest.main()
