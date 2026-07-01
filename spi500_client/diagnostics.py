from __future__ import annotations

from typing import Optional, Tuple


def describe_error_code(
    error_code: Optional[int],
    *,
    otap: Optional[int] = None,
) -> Tuple[Optional[str], Optional[str]]:
    if error_code is None or error_code == 0:
        return None, None

    if error_code == 26:
        return (
            "ZERO_CURRENT_TRIP",
            "Open-circuit or no measurable output current. Bench logs associate Error 26 with "
            "QSmpl markers ZeroCurrentTrip and abort error 26.",
        )

    if error_code == 24:
        detail = (
            "Current was detected on another output path. Bench logs associate Error 24 with "
            "QSmpl markers IonWrongTap,3 and OtherChanAdc while the final status still reports "
            "the selected OT."
        )
        if otap == 1:
            detail = (
                "Current was detected on output 3 while output 1 remained selected. Bench logs "
                "associate Error 24 with QSmpl markers IonWrongTap,3 and OtherChanAdc."
            )
        return ("CURRENT_DETECTED_ON_OTHER_OUTPUT", detail)

    if error_code == 22:
        detail = (
            "Current was detected on another output path. Bench logs associate Error 22 with "
            "QSmpl markers IonWrongTap,1 and OtherChanAdc while the final status still reports "
            "the selected OT."
        )
        if otap == 3:
            detail = (
                "Current was detected on output 1 while output 3 remained selected. Bench logs "
                "associate Error 22 with QSmpl markers IonWrongTap,1 and OtherChanAdc."
            )
        return ("CURRENT_DETECTED_ON_OTHER_OUTPUT", detail)

    return ("SPI500_ABORT_ERROR", "SPI500 reported an undocumented abort error code.")
