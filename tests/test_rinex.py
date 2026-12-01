from datetime import datetime, timezone, timedelta
from app.rinex import parse, export_gps, valid_records, GPS_EPOCH

def sample():
    t = datetime(2026,12,1,12,tzinfo=timezone.utc)
    week, toe = divmod(int((t-GPS_EPOCH).total_seconds()),604800)
    def fields(values):
        return "".join(f"{v:19.12E}" for v in values)
    lines = ["     3.04           N: GNSS NAV DATA    M".ljust(60)+"RINEX VERSION / TYPE",
             "".ljust(60)+"END OF HEADER",
             "G01 2026 12 01 12 00 00"+fields([0,0,0])]
    for row in [[1,0,0,0],[0,.01,0,5153.7],[toe,0,0,0],[0,.9,0,0],[0,0,week,0],[2,0,0,1],[toe,4,0,0]]:
        lines.append("    "+fields(row))
    return ("\n".join(lines)+"\n").encode(),t

def test_roundtrip():
    data,t = sample()
    _, records = parse(export_gps(data))
    assert records[0]["prn"] == 1
    assert records[0]["toe"] == t
    assert len(valid_records(records,t-timedelta(seconds=18))) == 1
    assert not valid_records(records,t+timedelta(hours=5))

def test_unhealthy():
    data,t = sample()
    _,records = parse(data)
    records[0]["health"] = 1
    assert not valid_records(records,t)


def test_mixed_glonass_and_sbas_boundaries():
    data,t = sample()
    lines = data.decode().splitlines()
    for count in (4,5):
        mixed = lines[:2]+["R01 2026 12 01 12 00 00"]+["    0"]*(count-1)+["S01 2026 12 01 12 00 00"]+["    0"]*3+lines[2:]
        _, records = parse(("\n".join(mixed)+"\n").encode())
        assert [r["prn"] for r in records] == [1]
