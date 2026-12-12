"""A small GRIB2 reader: just enough for NOAA GFS fields on a regular latitude/longitude
grid, packed the ways NOMADS sends them (simple, or complex with spatial differencing:
data representation templates 5.0, 5.2 and 5.3).

Doing this ourselves keeps the app free of a dependency on ecCodes; anything this reader
doesn't understand raises GribError, so a change at NOAA shows up as a clear message
rather than a wrong map.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

import numpy as np


class GribError(ValueError):
    pass


@dataclass
class Field:
    discipline: int
    category: int               # parameter category and number, e.g. (0, 0) temperature
    number: int
    surface: int                # type of first fixed surface: 1 ground, 100 isobaric, 103 above ground
    level: float                # its value: Pa for isobaric, metres above ground for 103
    ref_time: tuple             # (year, month, day, hour, minute)
    forecast_hours: int
    lat0: float                 # latitude of values[0, :] (degrees), rows go north to south
    lon0: float                 # longitude of values[:, 0]
    dlat: float                 # grid spacing, degrees (positive)
    dlon: float
    values: np.ndarray          # (nlat, nlon) float32, NaN where missing

    @property
    def key(self) -> tuple:
        return (self.discipline, self.category, self.number, self.surface, self.level)


def _smint(b: bytes) -> int:
    """GRIB's signed integers are sign-and-magnitude, not two's complement."""
    v = int.from_bytes(b, "big")
    top = 1 << (8 * len(b) - 1)
    return -(v & (top - 1)) if v & top else v


def _bits(data: bytes, start: int, count: int, width: int) -> tuple[np.ndarray, int]:
    """`count` unsigned integers of `width` bits each, starting at bit `start`. Returns
    them (int64) and the bit offset just past them."""
    if count == 0 or width == 0:
        return np.zeros(count, dtype=np.int64), start
    if width > 62:
        raise GribError(f"{width}-bit values aren't supported")
    end = start + count * width
    if end > len(data) * 8:
        raise GribError("data section is shorter than its description")
    first, last = start // 8, (end + 7) // 8
    bits = np.unpackbits(np.frombuffer(data, dtype=np.uint8, count=last - first, offset=first))
    bits = bits[start - first * 8:][:count * width].reshape(count, width).astype(np.int64)
    weights = np.left_shift(np.int64(1), np.arange(width - 1, -1, -1, dtype=np.int64))
    return bits @ weights, end


def _var_bits(data: bytes, start: int, widths: np.ndarray) -> np.ndarray:
    """One unsigned integer per entry of `widths` (bits each, may be 0), packed back to back."""
    n = len(widths)
    if n == 0:
        return np.zeros(0, dtype=np.int64)
    w = widths.astype(np.int64)
    maxw = int(w.max())
    if maxw == 0:
        return np.zeros(n, dtype=np.int64)
    if maxw > 62:
        raise GribError(f"{maxw}-bit values aren't supported")
    offs = start + np.concatenate(([0], np.cumsum(w)[:-1]))
    end = start + int(w.sum())
    if end > len(data) * 8:
        raise GribError("data section is shorter than its description")
    allbits = np.unpackbits(np.frombuffer(data, dtype=np.uint8))
    out = np.zeros(n, dtype=np.int64)
    # read bit k of every value at once; values narrower than k+1 bits are finished
    for k in range(maxw):
        live = w > k
        out[live] = (out[live] << 1) | allbits[offs[live] + k]
    return out


def _pad(bitpos: int) -> int:
    return (bitpos + 7) // 8 * 8


def _unpack(tmpl: int, s5: bytes, s7: bytes, npacked: int) -> np.ndarray:
    """The packed values of one message, scaled to physical units (float64)."""
    ref = struct.unpack(">f", s5[11:15])[0]
    e, d = _smint(s5[15:17]), _smint(s5[17:19])
    nbits = s5[19]
    data = s7[5:]
    if tmpl == 0:
        x, _ = _bits(data, 0, npacked, nbits)
    elif tmpl in (2, 3):
        missing_mgmt = s5[22]
        if missing_mgmt != 0:
            raise GribError("missing values inside complex packing aren't supported")
        ng = struct.unpack(">I", s5[31:35])[0]
        ref_w, nbits_w = s5[35], s5[36]
        ref_l = struct.unpack(">I", s5[37:41])[0]
        inc_l = s5[41]
        last_l = struct.unpack(">I", s5[42:46])[0]
        nbits_l = s5[46]
        pos = 0
        order = 0
        if tmpl == 3:
            order, nocts = s5[47], s5[48]
            if order not in (1, 2) or nocts == 0:
                raise GribError(f"spatial differencing of order {order} isn't supported")
            firsts = []
            for _ in range(order):
                v, pos = _bits(data, pos, 1, nocts * 8)
                firsts.append(int(v[0]))
            sign, pos = _bits(data, pos, 1, 1)
            mag, pos = _bits(data, pos, 1, nocts * 8 - 1)
            minsd = -int(mag[0]) if sign[0] else int(mag[0])
        grefs, pos = _bits(data, pos, ng, nbits)
        pos = _pad(pos)
        gwidths, pos = _bits(data, pos, ng, nbits_w)
        gwidths += ref_w
        pos = _pad(pos)
        glens, pos = _bits(data, pos, ng, nbits_l)
        glens = glens * inc_l + ref_l
        pos = _pad(pos)
        if ng:
            glens[-1] = last_l
        if int(glens.sum()) != npacked:
            raise GribError("group lengths don't add up to the number of values")
        x = np.repeat(grefs, glens) + _var_bits(data, pos, np.repeat(gwidths, glens))
        if order == 1:
            x = x + minsd
            x[0] = firsts[0]
            x = np.cumsum(x)
        elif order == 2:
            h = x + minsd
            d1 = np.empty_like(h)
            d1[0] = 0
            d1[1] = firsts[1] - firsts[0]
            d1[2:] = h[2:]
            d1 = np.cumsum(d1)          # first differences
            x = firsts[0] + np.cumsum(np.concatenate(([0], d1[1:])))
    else:
        raise GribError(f"data representation template 5.{tmpl} isn't supported")
    return (ref + x.astype(np.float64) * 2.0 ** e) / 10.0 ** d


def read(data: bytes) -> list[Field]:
    """Every field in a GRIB2 file (several messages one after another)."""
    fields = []
    i = 0
    while i < len(data):
        if data[i:i + 4] != b"GRIB":
            # NOMADS ends with nothing after the last message; tolerate trailing padding only
            if data[i:].strip(b"\0 \r\n"):
                raise GribError("not a GRIB2 file" if i == 0 else "junk between GRIB messages")
            break
        if len(data) < i + 16 or data[i + 7] != 2:
            raise GribError("not GRIB edition 2")
        discipline = data[i + 6]
        total = struct.unpack(">Q", data[i + 8:i + 16])[0]
        if total < 16 or i + total > len(data):
            raise GribError("truncated GRIB message")
        msg = data[i:i + total]
        i += total
        j = 16
        ref_time = None
        grid = None
        s5 = None
        bitmap = None
        prod = None
        while j < total - 4:
            slen, snum = struct.unpack(">IB", msg[j:j + 5])
            if slen < 5 or j + slen > total:
                raise GribError("bad GRIB section length")
            sec = msg[j:j + slen]
            j += slen
            if snum == 1:
                ref_time = (struct.unpack(">H", sec[12:14])[0], sec[14], sec[15], sec[16], sec[17])
            elif snum == 3:
                if struct.unpack(">H", sec[12:14])[0] != 0:
                    raise GribError("only regular latitude/longitude grids are supported")
                ni, nj = struct.unpack(">II", sec[30:38])
                basic, subdiv = struct.unpack(">II", sec[38:46])
                unit = 1e-6 if basic in (0, 0xFFFFFFFF) else basic / subdiv
                la1, lo1 = _smint(sec[46:50]) * unit, _smint(sec[50:54]) * unit
                di, dj = _smint(sec[63:67]) * unit, _smint(sec[67:71]) * unit
                scan = sec[71]
                if scan & 0xA0:          # -i (east to west) or columns first
                    raise GribError(f"scanning mode {scan:#x} isn't supported")
                grid = (ni, nj, la1, lo1, abs(di), abs(dj), bool(scan & 0x40))
            elif snum == 4:
                ptmpl = struct.unpack(">H", sec[7:9])[0]
                if ptmpl not in (0, 8):
                    raise GribError(f"product template 4.{ptmpl} isn't supported")
                fh = struct.unpack(">I", sec[18:22])[0]
                unit_code = sec[17]
                fh = fh * {0: 1 / 60, 1: 1, 2: 24, 10: 3, 11: 6, 12: 12}.get(unit_code, 1)
                lev = struct.unpack(">I", sec[24:28])[0]
                scale = _smint(sec[23:24])
                prod = (sec[9], sec[10], sec[22], lev / 10.0 ** scale if lev != 0xFFFFFFFF else 0.0, int(fh))
            elif snum == 5:
                s5 = sec
            elif snum == 6:
                ind = sec[5]
                if ind == 0:
                    bitmap = np.unpackbits(np.frombuffer(sec[6:], dtype=np.uint8)).astype(bool)
                elif ind != 255:
                    raise GribError("predefined or reused bitmaps aren't supported")
                else:
                    bitmap = None
            elif snum == 7:
                if grid is None or s5 is None or prod is None:
                    raise GribError("GRIB data section before its description")
                ni, nj, la1, lo1, di, dj, south_up = grid
                npts = ni * nj
                npacked = struct.unpack(">I", s5[5:9])[0]
                tmpl = struct.unpack(">H", s5[9:11])[0]
                vals = _unpack(tmpl, s5, sec, npacked)
                if bitmap is not None:
                    full = np.full(npts, np.nan)
                    mask = bitmap[:npts]
                    if int(mask.sum()) != len(vals):
                        raise GribError("bitmap doesn't match the number of values")
                    full[mask] = vals
                    vals = full
                elif len(vals) != npts:
                    raise GribError("number of values doesn't match the grid")
                arr = vals.reshape(nj, ni).astype(np.float32)
                lat0 = la1
                if south_up:                 # make rows run north to south
                    arr = arr[::-1]
                    lat0 = la1 + (nj - 1) * dj
                cat, num, surf, level, fh = prod
                fields.append(Field(discipline, cat, num, surf, level, ref_time, fh,
                                    lat0, lo1 % 360.0, dj, di, np.ascontiguousarray(arr)))
        # end of message
    return fields
