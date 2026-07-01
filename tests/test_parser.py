import unittest

from spi500_client.parser import (
    clean_response,
    infer_state,
    parse_qcfg,
    parse_qreclose,
    parse_qry,
    parse_qsmpl_log,
)


class ParserTests(unittest.TestCase):
    def test_parse_qcfg_reference_shape(self) -> None:
        raw = (
            "Model:500,SerialNum:ABC123,HardwareRev:1.0,FirmwareRev:2.3,BootLoaderRev:1.1,"
            "DSPRev:4.2,CPLDRev:3.5,SCRRev:1.2,Cal?:0,CalDate:2025-12-01,Vin:239.1,CV:48.0,"
            "BV:7,TMAX:24.1,26.9,27.6;"
        )
        parsed = parse_qcfg(raw)
        self.assertEqual(parsed.model, 500)
        self.assertEqual(parsed.serial_number, "ABC123")
        self.assertIs(parsed.cal_required, False)
        self.assertEqual(parsed.vin, 239.1)
        self.assertEqual(parsed.max_temps, [24.1, 26.9, 27.6])

    def test_parse_qry_done_reference_shape(self) -> None:
        raw = (
            "APPLYI:DONE ,MaxAC:500.009,AC:499.974,SAC:499.999,Avg:450.239,Dc:-0.045,Vin:239.09,"
            "Time:5.0084,BI1:0.00000,BI2:0.00000,ExtV:0.000000,ExtI:0.000,Tap:0.0000,0.100,"
            "Temps:24.10:26.90:27.60,Error:0,RA:1:1.22,OT:1,0.00,0.00,PMs:0.0,0.0,TS:0,0,0.000"
        )
        parsed = parse_qry(raw)
        self.assertEqual(parsed.mode, "APPLYI")
        self.assertEqual(parsed.state, "DONE")
        self.assertEqual(parsed.max_ac, 500.009)
        self.assertEqual(parsed.ac, 499.974)
        self.assertEqual(parsed.tap, 0.0)
        self.assertEqual(parsed.latch_tap, 0.1)
        self.assertEqual(parsed.range_value, 1)
        self.assertEqual(parsed.subrange, 1.22)
        self.assertEqual(parsed.otap, 1)
        self.assertEqual(parsed.temps, [24.1, 26.9, 27.6])

    def test_parse_qry_maps_error_26_to_open_circuit_diagnostic(self) -> None:
        raw = (
            "APPLYI:ABORT,MaxAC:0.003,AC:0.003,SAC:5.078,Avg:0.038,Dc:-0.004,Vin:205.07,"
            "Time:0.0167,BI1:0.00000,BI2:0.00000,ExtV:0.046582,ExtI:0.000,Tap:0.0000,0.050,"
            "Temps:24.00:23.00:23.00,Error:26,RA:3:0.50,OT:3,0.00,0.00,PMs:19.1,42.5,TS:905,0,0.000"
        )
        parsed = parse_qry(raw)
        self.assertEqual(parsed.error_code, 26)
        self.assertEqual(parsed.error_name, "ZERO_CURRENT_TRIP")
        self.assertIn("ZeroCurrentTrip", parsed.error_detail or "")

    def test_parse_qry_maps_error_24_to_wrong_output_diagnostic(self) -> None:
        raw = (
            "APPLYI:ABORT,MaxAC:0.000,AC:0.000,SAC:13.382,Avg:0.000,Dc:0.000,Vin:206.69,"
            "Time:0.0003,BI1:0.00000,BI2:0.00000,ExtV:0.058029,ExtI:0.000,Tap:0.0000,0.050,"
            "Temps:23.00:22.00:22.00,Error:24,RA:3:0.50,OT:1,0.00,0.00,PMs:22.1,42.1,TS:407,0,0.000"
        )
        parsed = parse_qry(raw)
        self.assertEqual(parsed.error_code, 24)
        self.assertEqual(parsed.error_name, "CURRENT_DETECTED_ON_OTHER_OUTPUT")
        self.assertIn("output 3", parsed.error_detail or "")

    def test_parse_qry_maps_error_22_to_wrong_output_diagnostic(self) -> None:
        raw = (
            "APPLYI:ABORT,MaxAC:0.000,AC:0.000,SAC:13.382,Avg:0.000,Dc:0.000,Vin:206.97,"
            "Time:0.0008,BI1:0.00000,BI2:0.00000,ExtV:0.051245,ExtI:0.000,Tap:0.0000,0.050,"
            "Temps:23.00:22.00:22.00,Error:22,RA:3:0.50,OT:3,0.00,0.00,PMs:18.3,42.1,TS:496,0,0.000"
        )
        parsed = parse_qry(raw)
        self.assertEqual(parsed.error_code, 22)
        self.assertEqual(parsed.error_name, "CURRENT_DETECTED_ON_OTHER_OUTPUT")
        self.assertIn("output 1", parsed.error_detail or "")

    def test_parse_qreclose_tolerates_spaces_and_missing_lists(self) -> None:
        raw = (
            "\nAPPLYI,WAIT ,NDX:0,msAtTime:23.4,msTotalTime:125.3,AC:199.262,SAC:0.00,"
            "ExtV:0.000000,ExtI:0.000,Tap:0.100,Vin:239.2,LI:0.04,MaxTemp:0.00,"
            "Temps:0.00:0.00:0.00,msTIMES:,Currents:;"
        )
        parsed = parse_qreclose(raw)
        self.assertEqual(parsed.mode, "APPLYI")
        self.assertEqual(parsed.state, "WAIT")
        self.assertEqual(parsed.ms_at_time, 23.4)
        self.assertEqual(parsed.ms_total_time, 125.3)
        self.assertEqual(parsed.ac, 199.262)
        self.assertEqual(parsed.ms_times, [])
        self.assertEqual(parsed.currents, [])

    def test_clean_response_strips_blank_lines_and_terminator(self) -> None:
        raw = "\r\n\r\nAPPLYI,DC_OFFSET,NDX:0,msAtTime:0.0;\r\n"
        self.assertEqual(clean_response(raw), "APPLYI,DC_OFFSET,NDX:0,msAtTime:0.0")

    def test_infer_state_handles_colon_and_comma_forms(self) -> None:
        self.assertEqual(infer_state("APPLYI:DONE ,MaxAC:500"), "DONE")
        self.assertEqual(infer_state("APPLYI,WAIT ,NDX:0"), "WAIT")

    def test_parse_qsmpl_log_extracts_timestamp_name_and_value(self) -> None:
        raw = (
            "0,Starting Apply,0.0000\n"
            "328,DflRms,4.9349\n"
            "568,OverCnt,117.0000\n"
            "568,OverVal,76.9250"
        )
        parsed = parse_qsmpl_log(raw)
        self.assertEqual(len(parsed), 4)
        self.assertEqual(parsed[0].timestamp_ms, 0)
        self.assertEqual(parsed[0].name, "Starting Apply")
        self.assertEqual(parsed[1].name, "DflRms")
        self.assertEqual(parsed[1].value, 4.9349)
        self.assertEqual(parsed[2].name, "OverCnt")
        self.assertEqual(parsed[2].value, 117.0)


if __name__ == "__main__":
    unittest.main()
