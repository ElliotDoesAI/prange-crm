from __future__ import annotations
import re

AREA_CODE_STATE: dict[str, str] = {}


def _add(state: str, codes: str) -> None:
    for code in codes.split():
        if code in AREA_CODE_STATE:
            raise ValueError(f"duplicate area code {code}")
        AREA_CODE_STATE[code] = state


_add("AL", "205 251 256 334 659 938")
_add("AK", "907")
_add("AZ", "480 520 602 623 928")
_add("AR", "327 479 501 870")
_add(
    "CA",
    "209 213 279 310 323 341 350 408 415 424 442 510 530 559 562 619 626 628 650 657 661 669 707 714 747 760 805 818 820 831 840 858 909 916 925 949 951",
)
_add("CO", "303 719 720 970 983")
_add("CT", "203 475 860 959")
_add("DE", "302")
_add("DC", "202 771")
_add("FL", "239 305 321 352 386 407 448 561 656 689 727 754 772 786 813 850 863 904 941 954")
_add("GA", "229 404 470 478 678 706 762 770 912 943")
_add("HI", "808")
_add("ID", "208 986")
_add("IL", "217 224 309 312 331 447 464 618 630 708 730 773 779 815 847 861 872")
_add("IN", "219 260 317 463 574 765 812 930")
_add("IA", "319 515 563 641 712")
_add("KS", "316 620 785 913")
_add("KY", "270 364 502 606 859")
_add("LA", "225 318 337 504 985")
_add("ME", "207")
_add("MD", "240 301 410 443 667")
_add("MA", "339 351 413 508 617 774 781 857 978")
_add("MI", "231 248 269 313 517 586 616 679 734 810 906 947 989")
_add("MN", "218 320 507 612 651 763 952")
_add("MS", "228 601 662 769")
_add("MO", "314 417 573 636 660 816")
_add("MT", "406")
_add("NE", "308 402 531")
_add("NV", "702 725 775")
_add("NH", "603")
_add("NJ", "201 551 609 640 732 848 856 862 908 973")
_add("NM", "505 575")
_add("NY", "212 315 332 347 363 516 518 585 607 631 646 680 716 718 838 845 914 917 929 934")
_add("NC", "252 336 704 743 828 910 919 980 984")
_add("ND", "701")
_add("OH", "216 220 234 283 326 330 380 419 440 513 567 614 740 937")
_add("OK", "405 539 580 918")
_add("OR", "458 503 541 971")
_add("PA", "215 223 267 272 412 445 484 570 582 610 717 724 814 835 878")
_add("RI", "401")
_add("SC", "803 839 843 854 864")
_add("SD", "605")
_add("TN", "423 615 629 731 865 901 931")
_add(
    "TX",
    "210 214 254 281 325 346 361 409 430 432 469 512 682 713 726 737 806 817 830 832 903 915 936 940 945 956 972 979",
)
_add("UT", "385 435 801")
_add("VT", "802")
_add("VA", "276 434 540 571 703 757 804 826 948")
_add("WA", "206 253 360 425 509 564")
_add("WV", "304 681")
_add("WI", "262 274 414 534 608 715 920")
_add("WY", "307")
_add("PR", "787 939")
_add("VI", "340")
_add("GU", "671")
_add("MP", "670")
_add("AS", "684")
_add("ON", "226 249 289 343 365 382 416 437 519 548 613 647 683 705 742 753 807 905 942")
_add("QC", "263 354 367 418 438 450 468 514 579 581 819 873")
_add("NS", "782 902")
_add("NB", "506")
_add("NL", "709 879")
_add("MB", "204 431")
_add("SK", "306 639")
_add("AB", "368 403 587 780 825")
_add("NT", "867")
_add("BC", "236 250 604 672 778")
_STATE_NPAS: dict[str, list[str]] = {}
for _code, _state in AREA_CODE_STATE.items():
    _STATE_NPAS.setdefault(_state, []).append(_code)
for _codes in _STATE_NPAS.values():
    _codes.sort()


def npa_for_number(phone: str | None) -> str | None:
    if not phone:
        return None
    digits = re.sub("\\D", "", phone)
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) != 10:
        return None
    return digits[:3]


def state_for_number(phone: str | None) -> str | None:
    npa = npa_for_number(phone)
    if npa is None:
        return None
    return AREA_CODE_STATE.get(npa)


def npas_for_state(state: str | None) -> list[str]:
    if not state:
        return []
    return list(_STATE_NPAS.get(state.strip().upper(), []))
