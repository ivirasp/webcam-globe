"""Utilidades geográficas compartidas por los importadores (sin dependencias externas)."""
import math

# Elipsoide GRS80 (ETRS89). A efectos de un mapa es idéntico a WGS84 (diferencia < 1 mm).
_A = 6378137.0
_F = 1 / 298.257222101
_K0 = 0.9996


def utm_to_wgs84(easting: float, northing: float, zone: int = 30, north: bool = True) -> tuple[float, float]:
    """Convierte coordenadas UTM (ETRS89) a (lat, lon) en grados.

    Serie de Krüger (Karney 2011), precisión submilimétrica dentro de la zona.
    """
    n = _F / (2 - _F)
    a_hat = _A / (1 + n) * (1 + n**2 / 4 + n**4 / 64)
    beta = [
        n / 2 - 2 * n**2 / 3 + 37 * n**3 / 96,
        n**2 / 48 + n**3 / 15,
        17 * n**3 / 480,
    ]
    delta = [
        2 * n - 2 * n**2 / 3 - 2 * n**3,
        7 * n**2 / 3 - 8 * n**3 / 5,
        56 * n**3 / 15,
    ]
    x = easting - 500000.0
    y = northing if north else northing - 10000000.0
    xi = y / (_K0 * a_hat)
    eta = x / (_K0 * a_hat)
    xi_p = xi - sum(b * math.sin(2 * j * xi) * math.cosh(2 * j * eta) for j, b in enumerate(beta, 1))
    eta_p = eta - sum(b * math.cos(2 * j * xi) * math.sinh(2 * j * eta) for j, b in enumerate(beta, 1))
    # Acotado a [-1, 1]: el redondeo cerca de los polos puede salirse un pelo del dominio de asin
    chi = math.asin(max(-1.0, min(1.0, math.sin(xi_p) / math.cosh(eta_p))))
    lat = chi + sum(d * math.sin(2 * j * chi) for j, d in enumerate(delta, 1))
    lon0 = math.radians((zone - 1) * 6 - 180 + 3)
    lon = lon0 + math.atan2(math.sinh(eta_p), math.cos(xi_p))
    return math.degrees(lat), math.degrees(lon)


def looks_like_utm(a: float, b: float) -> bool:
    """True si un par de valores no puede ser lat/lon en grados (p. ej. 4792953 / 507650)."""
    return abs(a) > 180 or abs(b) > 180


def to_float(v) -> float | None:
    """Convierte '43,26' / '43.26' / 43.26 a float; None si no se puede."""
    if v is None:
        return None
    try:
        f = float(str(v).strip().replace(",", "."))
    except ValueError:
        return None
    return f if math.isfinite(f) else None  # descarta "nan", "inf"


def web_url(u) -> str | None:
    """Devuelve la URL solo si es http(s); si no, None."""
    if not isinstance(u, str):
        return None
    u = u.strip()
    return u if u.startswith(("http://", "https://")) else None
