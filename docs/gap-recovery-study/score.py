"""Score the gap recovery study (timing only, so translation does not matter).

  python3 score.py <work dir> <ref arm> <cand arm>

Corpus: reference = the manifest's source_srt cues (UNC path mapped to /mnt/nas/Media) shifted by
offset_seconds and clipped to the clip. Recall = authored cue time covered by a generated cue;
outside share = generated cue time that covers no authored cue. Controls and Judd clips: the cues
the candidate has that the reference arm lacks. Also: per-clip gap/recovered counts from the
candidate's container log, and byte-identity of the two arms on clips where it reports 0 gaps.
"""

import json
import re
import sys
from pathlib import Path

TS = re.compile(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)")
GAPLINE = re.compile(
    r"Gap recovery for (.+?): (\d+) gap\(s\), (\d+) cue\(s\) recovered, dropped (\d+) by agreement, (\d+) by gates, (\d+) as runs"
)


def secs(h, m, s, ms):
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000


def cues(text):
    out = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip()):
        m = TS.search(block)
        if m:
            body = " ".join(block[m.end() :].split())
            out.append((secs(*m.groups()[:4]), secs(*m.groups()[4:]), body))
    return out


def union(iv):
    merged = []
    for s, e in sorted(iv):
        if merged and s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    return merged


def overlap(a, b):
    a, b = union(a), union(b)
    i = j = 0
    tot = 0.0
    while i < len(a) and j < len(b):
        lo, hi = max(a[i][0], b[j][0]), min(a[i][1], b[j][1])
        if hi > lo:
            tot += hi - lo
        if a[i][1] < b[j][1]:
            i += 1
        else:
            j += 1
    return tot


def length(iv):
    return sum(e - s for s, e in union(iv))


def find_srt(arm_dir, sub, stem):
    hits = sorted((arm_dir / sub).glob(f"{glob_escape(stem)}*.srt"))
    return hits[0] if hits else None


def glob_escape(s):
    return re.sub(r"([\[\]*?])", r"[\1]", s)


def gap_stats(log):
    stats = {}
    for m in GAPLINE.finditer(log.read_text(errors="replace")):
        stats[Path(m.group(1)).stem] = tuple(int(x) for x in m.groups()[1:])
    return stats


def main():
    work, ref, cand = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
    out = work / "out"
    gs = gap_stats(out / f"{cand}.container.log")
    manifest = json.loads((work / "manifest.json").read_text())
    tot = {
        "auth": 0.0,
        "ref_cov": 0.0,
        "cand_cov": 0.0,
        "ref_gen": 0.0,
        "ref_out": 0.0,
        "cand_gen": 0.0,
        "cand_out": 0.0,
    }
    print(
        "== corpus (recall / outside share per clip; gaps, recovered, dropped agr/gates/runs)"
    )
    identical_fail = []
    for clip in manifest:
        stem = Path(clip["clip_path"].replace("\\", "/")).stem
        src = Path(
            clip["source_srt"]
            .replace("\\", "/")
            .replace("//10.10.10.2/share/Media", "/mnt/nas/Media")
        )
        off, dur = clip["offset_seconds"], clip["duration_seconds"]
        if not src.exists():
            video = Path(clip["source_video"].replace("\\", "/").replace("//10.10.10.2/share/Media", "/mnt/nas/Media"))
            alts = sorted(video.parent.glob(glob_escape(video.stem) + ".*srt"))
            if not alts:
                print(f"  NOREF {stem}: {src.name} gone, no sibling subtitle")
                continue
            print(f"  REF-FALLBACK {stem}: {src.name} gone, using {alts[0].name}")
            src = alts[0]
        auth = [
            (max(0, s - off), min(dur, e - off))
            for s, e, _ in cues(src.read_text(errors="replace"))
            if e > off and s < off + dur
        ]
        r, c = find_srt(out / ref, "corpus", stem), find_srt(out / cand, "corpus", stem)
        if not r or not c:
            print(f"  MISSING {stem}: ref={bool(r)} cand={bool(c)}")
            continue
        riv = [(s, e) for s, e, _ in cues(r.read_text(errors="replace"))]
        civ = [(s, e) for s, e, _ in cues(c.read_text(errors="replace"))]
        a = length(auth)
        row = {
            "auth": a,
            "ref_cov": overlap(auth, riv),
            "cand_cov": overlap(auth, civ),
            "ref_gen": length(riv),
            "cand_gen": length(civ),
        }
        row["ref_out"] = row["ref_gen"] - row["ref_cov"]
        row["cand_out"] = row["cand_gen"] - row["cand_cov"]
        for k in tot:
            tot[k] += row[k]
        g = gs.get(stem)
        same = r.read_bytes() == c.read_bytes()
        if (g is None or g[0] == 0) and not same:
            identical_fail.append(stem)
        r_rec = row["ref_cov"] / a if a else 0.0
        c_rec = row["cand_cov"] / a if a else 0.0
        print(
            f"  {stem[:48]:48} recall {r_rec:.3f}->{c_rec:.3f}  "
            f"cues {len(riv)}->{len(civ)}  gap={g}  {'same' if same else 'DIFF'}"
        )
    print(
        f"\nCORPUS recall {tot['ref_cov'] / tot['auth']:.4f} -> {tot['cand_cov'] / tot['auth']:.4f}"
    )
    print(
        f"CORPUS outside share {100 * tot['ref_out'] / tot['ref_gen']:.2f}% -> {100 * tot['cand_out'] / tot['cand_gen']:.2f}%"
    )
    warn = (out / f"{cand}.container.log").read_text(errors="replace").count("Gap recovery failed")
    print(f"recovery failures logged: {warn}")
    print(f"no-gap clips not byte-identical: {identical_fail or 'none'}")
    print(
        f"clips with no gap line in the log: {sorted(set(Path(c['clip_path'].replace(chr(92), '/')).stem for c in manifest) - set(gs))}"
    )
    for sub in ("controls", "judd"):
        print(f"\n== {sub}")
        for c in sorted((out / cand / sub).glob("*.srt")):
            stem = c.name.split(".")[0]
            r = next(iter(sorted((out / ref / sub).glob(f"{stem}.*srt"))), None)
            rset = (
                {
                    (round(s, 1), round(e, 1), t)
                    for s, e, t in cues(r.read_text(errors="replace"))
                }
                if r
                else set()
            )
            new = [
                x
                for x in cues(c.read_text(errors="replace"))
                if (round(x[0], 1), round(x[1], 1), x[2]) not in rset
            ]
            print(
                f"  {stem}: log={gs.get(Path(c.name).stem.split('.')[0]) or [v for k, v in gs.items() if k.startswith(stem)]}  "
                f"cues ref={len(rset)} cand={len(cues(c.read_text(errors='replace')))}  not-in-ref={len(new)}"
            )
            for s, e, t in new:
                print(f"      {s:7.1f}-{e:7.1f}  {t[:90]}")


if __name__ == "__main__":
    main()
