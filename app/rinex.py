"""GPS LNAV validation and GPS-only RINEX 2.11 export."""
from datetime import datetime, timedelta, timezone
import math
import re

GPS_EPOCH = datetime(1980,1,6,tzinfo=timezone.utc)

def parse(data):
    lines = data.decode("ascii").splitlines()
    if not lines or "RINEX VERSION / TYPE" not in lines[0] or lines[0][20:21] != "N":
        raise ValueError("Not a navigation file")
    version = float(lines[0][:9])
    if not 2 <= version < 4:
        raise ValueError("Unsupported RINEX version")
    end = next((i for i,l in enumerate(lines) if "END OF HEADER" in l),None)
    if end is None:
        raise ValueError("Missing header terminator")
    records = []
    i = end+1
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if version >= 3:
            if not re.match(r"^[A-Z]\d{2}\s+\d{4}\s", line):
                raise ValueError(f"Invalid navigation record header at line {i+1}")
            if not line.startswith("G"):
                # Skip non-GPS records by their actual boundaries, not assumed lengths.
                i += 1
                while i < len(lines) and not re.match(r"^[A-Z]\d{2}\s+\d{4}\s", lines[i]):
                    i += 1
                continue
        n = 8
        block = lines[i:i+n]
        i += n
        if len(block)!=n or (version >= 3 and any(re.match(r"^[A-Z]\d{2}\s+\d{4}\s", s) for s in block[1:])):
            raise ValueError("Truncated record")
        if version >= 3 and not line.startswith("G"):
            continue
        start = 23 if version >= 3 else 22
        indent = 4 if version >= 3 else 3
        fields = line[:start].split()
        prn = int(fields[0].lstrip("G"))
        y,m,d,h,minute = map(int,fields[1:6])
        if y < 100:
            y += 1900 if y >= 80 else 2000
        toc = datetime(y,m,d,h,minute,tzinfo=timezone.utc)+timedelta(seconds=float(fields[6]))
        def values(s,offset,count):
            result=[]
            for j in range(count):
                field=s[offset+19*j:offset+19*(j+1)].strip()
                result.append(float(field.replace("D","E").replace("d","e")) if field else None)
            return result
        clock=values(line,start,3)
        rows=[values(s,indent,4) for s in block[1:]]
        toe,week,health,fit=rows[2][0],rows[4][2],rows[5][1],rows[6][1]
        required=clock+[v for row in rows[:4] for v in row]+[rows[4][2],rows[5][1]]
        if any(v is None or not math.isfinite(v) for v in required):
            raise ValueError("Missing or nonfinite GPS field")
        if not 1<=prn<=32 or not 0<=toe<604800 or week<0 or week!=int(week):
            raise ValueError("Invalid GPS PRN, TOE or week")
        if not 0<=rows[1][1]<1 or rows[1][3]<=0:
            raise ValueError("Invalid orbital parameters")
        reference_week=int((toc-GPS_EPOCH).total_seconds()//604800)
        week=int(week)
        if week<1024:
            week+=1024*round((reference_week-week)/1024)
        toe_time=GPS_EPOCH+timedelta(weeks=week,seconds=toe)
        if abs((toe_time-toc).total_seconds())>86400:
            raise ValueError("GPS week/TOE inconsistent with TOC")
        records.append(dict(prn=prn,toc=toc,toe=toe_time,health=health,fit=fit,clock=clock,rows=rows))
    if not records:
        raise ValueError("No GPS records")
    return lines[:end+1],records

def valid_records(records, scene_utc, gps_utc_offset=18):
    if scene_utc.tzinfo is None:
        raise ValueError("Scene time must be timezone aware")
    gps_time=scene_utc.astimezone(timezone.utc)+timedelta(seconds=gps_utc_offset)
    result={}
    for r in records:
        fit=r["fit"] if r["fit"] and r["fit"]>=4 else 4
        if r["health"]!=0 or abs((gps_time-r["toe"]).total_seconds())>min(fit/2,2)*3600:
            continue
        if abs((gps_time-r["toc"]).total_seconds())>7200:
            continue
        p=r["prn"]
        if p not in result or r["toc"]>result[p]["toc"]:
            result[p]=r
    return result

def export_gps(data):
    header,records=parse(data)
    def label(value,name):
        return value.ljust(60)+name
    out=[label("     2.11           N: GPS NAV DATA","RINEX VERSION / TYPE"),
         label("GNSS EPHEMERIS SYNC","PGM / RUN BY / DATE")]
    for line in header:
        if line[60:].strip() in ("ION ALPHA","ION BETA","DELTA-UTC: A0,A1,T,W","LEAP SECONDS"):
            out.append(line)
        elif line[60:].strip()=="IONOSPHERIC CORR" and line[:4] in ("GPSA","GPSB"):
            out.append(label("  "+line[5:53], "ION ALPHA" if line[:4]=="GPSA" else "ION BETA"))
    out.append(label("","END OF HEADER"))
    def field(v):
        return " "*19 if v is None else f"{v:19.12E}".replace("E","D")
    for r in records:
        t=r["toc"]
        prefix=f"{r['prn']:2d} {t.year%100:02d} {t.month:2d} {t.day:2d} {t.hour:2d} {t.minute:2d}{t.second+t.microsecond/1e6:5.1f}"
        out.append(prefix+"".join(map(field,r["clock"])))
        out.extend("   "+"".join(map(field,row)) for row in r["rows"])
    return ("\n".join(out)+"\n").encode("ascii")
