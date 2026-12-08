from __future__ import annotations
import re

AREA_CODE_TZ: dict[str, str] = {}


def _add(zone: str, codes: str) -> None:
    for code in codes.split():
        if code in AREA_CODE_TZ:
            raise ValueError(f"duplicate area code {code}")
        AREA_CODE_TZ[code] = zone


_add(
    "America/New_York",
    "203 475 860 959 302 202 771 239 305 321 352 386 407 561 656 689 727 754 772 786 813 863 904 941 954 229 404 470 478 678 706 762 770 912 943 260 317 463 574 765 812 930 502 606 859 207 240 301 410 443 667 339 351 413 508 617 774 781 857 978 231 248 269 313 517 586 616 679 734 810 906 947 989 603 201 551 609 640 732 848 856 862 908 973 212 315 332 347 363 516 518 585 607 631 646 680 716 718 838 845 914 917 929 934 252 336 704 743 828 910 919 980 984 216 220 234 283 326 330 380 419 440 513 567 614 740 937 215 223 267 272 412 445 484 570 582 610 717 724 814 835 878 401 803 839 843 854 864 423 865 802 276 434 540 571 703 757 804 826 948 304 681",
)
_add(
    "America/Chicago",
    "205 251 256 334 659 938 327 479 501 870 448 850 217 224 309 312 331 447 464 618 630 708 730 773 779 815 847 861 872 219 319 515 563 641 712 316 620 785 913 270 364 225 318 337 504 985 218 320 507 612 651 763 952 228 601 662 769 314 417 573 636 660 816 308 402 531 701 405 539 580 918 605 615 629 731 901 931 210 214 254 281 325 346 361 409 430 432 469 512 682 713 726 737 806 817 830 832 903 936 940 945 956 972 979 262 274 414 534 608 715 920",
)
_add("America/Denver", "303 719 720 970 983 208 986 406 505 575 385 435 801 307 915")
_add("America/Phoenix", "480 520 602 623 928")
_add(
    "America/Los_Angeles",
    "209 213 279 310 323 341 350 408 415 424 442 510 530 559 562 619 626 628 650 657 661 669 707 714 747 760 805 818 820 831 840 858 909 916 925 949 951 702 725 775 458 503 541 971 206 253 360 425 509 564",
)
_add("America/Anchorage", "907")
_add("Pacific/Honolulu", "808")
_add(
    "America/Toronto",
    "226 249 289 343 365 382 416 437 519 548 613 647 683 705 742 753 807 905 942 263 354 367 418 438 450 468 514 579 581 819 873",
)
_add("America/Halifax", "782 902 506")
_add("America/St_Johns", "709 879")
_add("America/Winnipeg", "204 431")
_add("America/Regina", "306 639")
_add("America/Edmonton", "368 403 587 780 825 867")
_add("America/Vancouver", "236 250 604 672 778")
_add("America/Puerto_Rico", "787 939 340")
_add("Pacific/Guam", "671 670")
_add("Pacific/Pago_Pago", "684")


def area_code_of(phone: str | None) -> str | None:
    if not phone:
        return None
    digits = re.sub("\\D", "", phone)
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) != 10:
        return None
    return digits[:3]


def timezone_for_phone(phone: str | None) -> str | None:
    ac = area_code_of(phone)
    if ac is None:
        return None
    return AREA_CODE_TZ.get(ac)
