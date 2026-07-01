# SPI500 Communication

This document summarizes the protocol implemented in `spi500_client/client.py` for the Megger SPI500.

## Sources Used

- [`../spilogRequested500A.txt`](../spilogRequested500A.txt)
- [`../spilog20_Output.txt`](../spilog20_Output.txt)
- [`../docs/spi500_logs/spilog500A.txt`](../docs/spi500_logs/spilog500A.txt)
- [`../docs/spi500_logs/spilog5A.txt`](../docs/spi500_logs/spilog5A.txt)
- [`../docs/spi500_logs/spilogOut.txt`](../docs/spi500_logs/spilogOut.txt)
- [`../docs/spi500_logs/spilogOut2.txt`](../docs/spi500_logs/spilogOut2.txt)
- [`../docs/spi500_logs/spilog5A1s.txt`](../docs/spi500_logs/spilog5A1s.txt)
- [`../Basic Commands to Drive Current Using SPI500.docx`](../Basic%20Commands%20to%20Drive%20Current%20Using%20SPI500.docx)
- [`../Example of running output current using SPI500.docx`](../Example%20of%20running%20output%20current%20using%20SPI500.docx)
- [`../SMRT_command_set.txt`](../SMRT_command_set.txt)

## Transport

- Protocol: synchronous TCP
- Runtime uses `config/spi500_hosts.ini` with targets named `spi500.<target>`
- Logs in [`../docs/spi500_logs/logwiresharkspi500.txt`](../docs/spi500_logs/logwiresharkspi500.txt) confirm `UDP 8001` for discovery and `TCP 8000` for the ASCII session
- Code currently keeps `8000` as the technical fallback when no configuration is provided
- Initial connection timeout: `3.0 s`
- Default command timeout: `2.0 s`
- Default in-test polling interval: `50 ms`
- Incremental buffered reads via `recv`

## Framing Rules

- Every TX command ends with `;`
- Some responses appear with `;`, while others in logs appear without a visible terminator
- The implementation treats a response as complete when:
  - `;` is found, or
  - a short inactivity window occurs after bytes have already been received

This decision exists because logs show multi-line payloads and also responses that seem truncated by logger behavior.

## Recommended Local Configuration

The local operational flow should prefer an INI file at:

- `config/spi500_hosts.ini`

Expected format:

```ini
[spi500.default]
host = 169.254.0.10
port = 8000
connect_timeout = 3.0
command_timeout = 2.0
poll_interval = 0.05
line_input_mode = 240
```

Versioned reference file:

- `config/spi500_hosts.example.ini`

Typical tool usage:

```bash
python3 -m tools.spi500_connection_probe --target default
```

CLI overrides are also available:

- `--host`
- `--port`
- `--timeout`
- `--poll-interval`
- `--line-input-mode`

## Discovery and Session Open

Logs in [`../docs/spi500_logs/logwiresharkspi500.txt`](../docs/spi500_logs/logwiresharkspi500.txt) show two distinct phases:

- broadcast discovery on `UDP 8001` with payload `MEGGER`
- command session open on `TCP 8000`

Observed snippets:

- `169.254.215.105 -> 255.255.255.255 UDP 8001 Len=6 "MEGGER"`
- `169.254.183.41 -> 255.255.255.255 UDP 8001 Len=27 "SP-...;"`
- `169.254.215.105 -> 169.254.183.41 TCP 55296 -> 8000 [SYN]`

## Implemented Commands

- `QCFG;`
- `QRY;`
- `QRECLOSE;`
- `CLEAR;`
- `OTAP,<tap>,<numBoosters>,<S|P>[,<FullSampleFeedback>];`
- `MAXI,<max current>;`
- `RA,<range>;`
- `RA,FromI,<current>;`
- `WAVEDEC,<decimation>;`
- `FEEDBACK,<mode>;`
- `SCRFA,<angle>;`
- `APPLYI,<...>;`
- `ABORT;`

## Observed Test Sequence

Base `500 A` for `5 s` sequence from [`../spilogRequested500A.txt`](../spilogRequested500A.txt):

```text
CLEAR;
OTAP,1,0,P,0;
CLEAR;
MAXI,575;
RA,FromI,575.0;
WAVEDEC,1;
CLEAR;
FEEDBACK,SAMPLE;
SCRFA,50;
APPLYI,500,5000.000,0,0.000,-1.0000,1,0.200,0,-1.0,20,0,0;
QReclose;
...
APPLYI:DONE ,MaxAC:500.009,...
```

Bench-validated real sequence for `5 A` for `1 s` on output `3`, compared with [`../docs/spi500_logs/spilog5A1s.txt`](../docs/spi500_logs/spilog5A1s.txt):

```text
;
QCFG;
;
LineInputMode,240;
su;
OTAP,3,0,S,0;     # official-style preselect used by the CLI before the test program
CLEAR;
OTAP,3,0,S,0;
CLEAR;
TRIPMODE,0,8,5;
MAXI,5.75;
RA,FromI,5.8;
WAVEDEC,1;
QSmpl;
QSmpl,next;
CLEAR;
FEEDBACK,SAMPLE;
SCRFA,50;
APPLYI,5,1000.000,0,0.000,-1.0000,1,0.200,0,-1.0,20,0,0;
QReclose;
...
APPLYI,DONE ,NDX:0,...
```

## Physical Output Selection

Physical logs in [`../docs/spi500_logs/spilogOut2.txt`](../docs/spi500_logs/spilogOut2.txt) show that physical output selection happens in the first `OTAP` parameter.

Observed examples:

```text
OTAP,1,0,P,0;
OTAP,2,0,P,0;
OTAP,3,0,P,0;
```

After switching, the final response reflects `OT:1`, `OT:2`, or `OT:3`.

Bench-confirmed physical mapping:

- `OTAP,1,0,P,0;`
  output `1` selects `500 A (2500 A Max) Bus`
- `OTAP,2,0,P,0;`
  output `2` selects `125 A (500 A Max) Camlock`
- `OTAP,3,0,P,0;`
  output `3` selects `25 A (100 A Max) Binding`

Current implementation:

- API uses `CurrentTestParameters.output_channel`
- CLI exposes `--output`
- `--tap` remains accepted as legacy alias
- client still emits `OTAP,<output_channel>,...` internally

## Polling and States

Primary in-test polling uses `QRECLOSE;`.

Current practical validation:

- `QRECLOSE` responded correctly during real active tests
- `QRECLOSE` was bench-validated during real active tests
- `QRY` should still not be treated as a reliable equivalent to main polling in the validated Ethernet session
- `;` remains the most reliable session-status query outside active tests
- therefore operational bench probes use `;` for session status and treat out-of-test `QRECLOSE` as optional

Observed states:

- `DC_OFFSET`
- `START`
- `WAIT`
- `APPLY`
- `DONE`

Consistently captured on real bench so far:

- `DC_OFFSET`
- `APPLY`
- `DONE`

`START` and `WAIT` are still seen in official-software logs, but can be missed depending on effective polling cadence.

For bench profiles that need those transient states, `QRECLOSE` cadence can be reduced per profile via `test_poll_interval`.

Parser-documented handled states:

- `IDLE`
- `START`
- `WAIT`
- `APPLY`
- `TRIP`
- `DONE`
- `ABORT`
- `DC_OFFSET`

## Parsing

Parsing is implemented in [`parser.py`](../spi500_client/parser.py).

Models used:

- [`SpiConfig`](../spi500_client/models.py)
- [`SpiStatus`](../spi500_client/models.py)
- [`SpiRecloseStatus`](../spi500_client/models.py)
- [`TestResult`](../spi500_client/models.py)

The parser is tolerant to:

- extra spaces in states like `WAIT `
- missing fields
- empty lists like `msTIMES:` and `Currents:`
- `Tap` with two values in `QRY`
- final response in `APPLYI:DONE,...` format

## Important Behaviors

- The direct current CLI performs an official-style output preselect before the
  normal test program. Bench evidence in `spilog5a25a50a.txt` showed output 1
  needs the preselect path to get the expected `MaxPwm`, `%FullScale`, and
  current behavior. Follow-up bench runs on 2026-06-30 showed no extra
  post-preselect delay is required by default.
- `QRECLOSE` is preferred over `QRY` for in-test polling
- polling loop was adjusted to avoid double `poll_interval` wait, aligning cadence with observed official-software behavior
- final response may arrive outside a `QRECLOSE` query, so the client performs one additional pending read
- on error, timeout, or interruption, client attempts `ABORT;` before ending

## New Bench Evidence

Logs [`../docs/spi500_logs/spilogOpen.txt`](../docs/spi500_logs/spilogOpen.txt),
[`../docs/spi500_logs/spilogCurrentwasDetected.txt`](../docs/spi500_logs/spilogCurrentwasDetected.txt),
and [`../docs/spi500_logs/spilogCurrentwasDetected2.txt`](../docs/spi500_logs/spilogCurrentwasDetected2.txt)
refine SPI500 abort interpretation.

Current inferences from those logs:

- final `QRY` with `Error:26` appears with `ZeroCurrentTrip` in `QSmpl`
  and should be treated as open circuit or no measurable current
- `Error:24` appears with `IonWrongTap,3` and `OtherChanAdc` when final
  selection still reports `OT:1`; this indicates current detected on another output
- `Error:22` appears with `IonWrongTap,1` and `OtherChanAdc` when final
  selection still reports `OT:3`; this also indicates current detected on another output
- based on that, client keeps an optional pre-check with `;` before `APPLYI`,
  but the default bench path leaves it disabled because official-software logs show
  that querying status between range setup and `APPLYI` can disturb range behavior

These readings are still bench inferences, not an official Megger table.

## Logging

Client emits TX/RX logs in the following format:

```text
TX > QRECLOSE;
RX < APPLYI,APPLY,...
```

It can also write raw session JSONL.

## Known Gaps

- repository still depends on manual creation of `config/spi500_hosts.ini`
- technical fallback `5000` did not come from an explicit connect log
- `QCFG;` has already been validated on real bench via TCP `8000` session
- `QRY;` is still not validated as useful polling in active Ethernet flow
- hardware validation is still pending for whether all responses always include `;`
