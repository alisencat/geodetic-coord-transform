"""
互联网地图偏移坐标系互转模块（WGS84/CGCS2000 <-> GCJ-02 <-> BD-09）。
仅用于电子地图叠加核对与互联网坐标兼容，反向转换采用高精度迭代纠偏确保可逆闭环。
"""

from __future__ import annotations

import math


_PI = math.pi
_A = 6378245.0
_EE = 0.00669342162296594323
_X_PI = _PI * 3000.0 / 180.0


def out_of_china(lat: float, lon: float) -> bool:
    """粗略判断是否在中国大陆及周边加密矩形范围外。"""
    return not (72.004 <= lon <= 137.8347 and 0.8293 <= lat <= 55.8271)


def _transform_lat(x: float, y: float) -> float:
    ret = -100.0 + 2.0 * x + 3.0 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * math.sqrt(abs(x))
    ret += (20.0 * math.sin(6.0 * x * _PI) + 20.0 * math.sin(2.0 * x * _PI)) * 2.0 / 3.0
    ret += (20.0 * math.sin(y * _PI) + 40.0 * math.sin(y / 3.0 * _PI)) * 2.0 / 3.0
    ret += (160.0 * math.sin(y / 12.0 * _PI) + 320.0 * math.sin(y * _PI / 30.0)) * 2.0 / 3.0
    return ret


def _transform_lon(x: float, y: float) -> float:
    ret = 300.0 + x + 2.0 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * math.sqrt(abs(x))
    ret += (20.0 * math.sin(6.0 * x * _PI) + 20.0 * math.sin(2.0 * x * _PI)) * 2.0 / 3.0
    ret += (20.0 * math.sin(x * _PI) + 40.0 * math.sin(x / 3.0 * _PI)) * 2.0 / 3.0
    ret += (150.0 * math.sin(x / 12.0 * _PI) + 300.0 * math.sin(x / 30.0 * _PI)) * 2.0 / 3.0
    return ret


def _delta(lat: float, lon: float) -> tuple[float, float]:
    dlat = _transform_lat(lon - 105.0, lat - 35.0)
    dlon = _transform_lon(lon - 105.0, lat - 35.0)
    rad_lat = lat / 180.0 * _PI
    magic = math.sin(rad_lat)
    magic = 1.0 - _EE * magic * magic
    sqrt_magic = math.sqrt(magic)
    dlat = (dlat * 180.0) / ((_A * (1.0 - _EE)) / (magic * sqrt_magic) * _PI)
    dlon = (dlon * 180.0) / (_A / sqrt_magic * math.cos(rad_lat) * _PI)
    return dlat, dlon


def wgs84_to_gcj02(lat: float, lon: float) -> tuple[float, float]:
    """WGS84 / CGCS2000 经纬度转 GCJ-02（火星坐标）。"""
    if out_of_china(lat, lon):
        return lat, lon
    dlat, dlon = _delta(lat, lon)
    return lat + dlat, lon + dlon


def gcj02_to_wgs84(lat: float, lon: float, tol: float = 1e-10, max_iter: int = 30) -> tuple[float, float]:
    """GCJ-02（火星坐标）高精度迭代反算回 WGS84 / CGCS2000，往返误差 < 1e-9°。"""
    if out_of_china(lat, lon):
        return lat, lon
    w_lat, w_lon = lat, lon
    for _ in range(max_iter):
        g_lat, g_lon = wgs84_to_gcj02(w_lat, w_lon)
        d_lat = g_lat - lat
        d_lon = g_lon - lon
        w_lat -= d_lat
        w_lon -= d_lon
        if abs(d_lat) < tol and abs(d_lon) < tol:
            break
    return w_lat, w_lon


def gcj02_to_bd09(lat: float, lon: float) -> tuple[float, float]:
    """GCJ-02 转 BD-09（百度坐标）。"""
    z = math.hypot(lon, lat) + 0.00002 * math.sin(lat * _X_PI)
    theta = math.atan2(lat, lon) + 0.000003 * math.cos(lon * _X_PI)
    return z * math.sin(theta) + 0.006, z * math.cos(theta) + 0.0065


def bd09_to_gcj02(lat: float, lon: float, tol: float = 1e-10, max_iter: int = 30) -> tuple[float, float]:
    """BD-09 高精度迭代反算回 GCJ-02，消除单步近似截断误差（往返误差 < 1e-9°）。"""
    x = lon - 0.0065
    y = lat - 0.006
    z = math.hypot(x, y) - 0.00002 * math.sin(y * _X_PI)
    theta = math.atan2(y, x) - 0.000003 * math.cos(x * _X_PI)
    g_lat, g_lon = z * math.sin(theta), z * math.cos(theta)
    for _ in range(max_iter):
        b_lat, b_lon = gcj02_to_bd09(g_lat, g_lon)
        d_lat = b_lat - lat
        d_lon = b_lon - lon
        g_lat -= d_lat
        g_lon -= d_lon
        if abs(d_lat) < tol and abs(d_lon) < tol:
            break
    return g_lat, g_lon


def wgs84_to_bd09(lat: float, lon: float) -> tuple[float, float]:
    """WGS84 / CGCS2000 转 BD-09。"""
    glat, glon = wgs84_to_gcj02(lat, lon)
    return gcj02_to_bd09(glat, glon)


def bd09_to_wgs84(lat: float, lon: float) -> tuple[float, float]:
    """BD-09 高精度反算回 WGS84 / CGCS2000。"""
    glat, glon = bd09_to_gcj02(lat, lon)
    return gcj02_to_wgs84(glat, glon)
