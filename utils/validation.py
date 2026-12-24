#!/usr/bin/env python3

from typing import Any


def is_int(value: Any) -> bool:
    # bool は int のサブクラスのため、true/false が数値として通らないよう除外する
    return isinstance(value, int) and not isinstance(value, bool)


def is_number(value: Any) -> bool:
    return is_int(value) or isinstance(value, float)
