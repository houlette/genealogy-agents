#!/usr/bin/env python3
"""Generalizable community ledger for homonym disambiguation, parcel chains, fiscal persistence, and FAN overlaps.

    python3 tools/community_ledger.py summary
    python3 tools/community_ledger.py summary --community rowan-cabarrus-nc
    python3 tools/community_ledger.py homonyms --surname Trexler
    python3 tools/community_ledger.py overlap --community rowan-cabarrus-nc
    python3 tools/community_ledger.py check

Works for any ancestral settlement or cluster (colonial/frontier creek tracts and annual tax
companies, German Hoefe/Kontraktenprotokolle and Paten networks, French notarial partages and
hameaux, Polish village households, or Irish townland leases). Reads ledgers declared under
'communities' in project.json or stored at sources/community-ledger-*.json.
"""
import argparse
import glob
import json
import os
import re
import sys
from collections import defaultdict

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

import person as P  # noqa: E402
import prior_work as pw  # noqa: E402
import project_config as cfg  # noqa: E402

OUT_TRANSFER_TYPES = {"deed", "gift_deed", "sale", "partition", "devise", "conveyance", "grant_out"}
GENERIC_NEIGHBOR_STOPWORDS = {
    "widow", "heirs", "estate", "deceased", "decd", "creek", "river", "branch", "fork",
    "road", "line", "corner", "tract", "land", "church", "school", "county", "state",
    "north", "south", "east", "west", "little", "great", "dutch", "second", "older",
    "senior", "junior", "senr", "junr", "capt", "captain", "company", "esquire",
}


def discover_ledgers(project_dir=None, community=None):
    """Return list of (slug, abs_path) for community ledger JSON files."""
    proj = project_dir or cfg.PROJECT_DIR
    found = []
    seen = set()
    for c in cfg.CONFIG.get("communities") or ():
        lrel = c.get("ledger")
        slug = c.get("id") or ""
        if community and slug != community and pw.fold(c.get("name", "")) != pw.fold(community):
            continue
        if lrel:
            ap = os.path.join(proj, lrel)
            if os.path.exists(ap) and os.path.realpath(ap) not in seen:
                seen.add(os.path.realpath(ap))
                found.append((slug or os.path.basename(lrel), ap))
    for ap in sorted(glob.glob(os.path.join(proj, "sources", "community-ledger-*.json"))):
        rp = os.path.realpath(ap)
        if rp in seen:
            continue
        try:
            with open(ap, encoding="utf-8") as fh:
                data = json.load(fh)
            slug = data.get("community") or os.path.splitext(os.path.basename(ap))[0]
        except Exception:
            slug = os.path.splitext(os.path.basename(ap))[0]
        if community and slug != community:
            continue
        seen.add(rp)
        found.append((slug, ap))
    return found


def _known_source_paths(project_dir):
    known = set()
    src_root = os.path.join(project_dir, "sources")
    if os.path.isdir(src_root):
        for dp, _, files in os.walk(src_root):
            for f in files:
                known.add(os.path.relpath(os.path.join(dp, f), project_dir).replace(os.sep, "/"))
    manifest = os.path.join(project_dir, (cfg.CONFIG.get("archive") or {}).get("manifest", "sources-manifest.tsv"))
    if os.path.exists(manifest):
        with open(manifest, encoding="utf-8") as fh:
            for line in fh:
                if line.strip() and not line.startswith("#"):
                    known.add(line.split("\t")[0].strip())
    return known


def _literacy_class(lit_str):
    """Classify literacy into 'signs', 'mark', or ''."""
    s = (lit_str or "").strip().lower()
    if not s or s == "unknown":
        return ""
    if s.startswith("mark") or "by mark" in s or "his mark" in s or "her mark" in s:
        return "mark"
    if s.startswith("sign") or "literate" in s or "autograph" in s or "kurrent" in s:
        return "signs"
    return ""


def compute_parcel_remainders(ledger):
    """Return list of dicts describing parcels whose outbound conveyances leave an untraced remainder."""
    remainders = []
    for p in ledger.get("parcels") or ():
        total = p.get("measure")
        if not isinstance(total, (int, float)) or total <= 0:
            continue
        owner = p.get("owner")
        transfers = p.get("transfers") or []
        if not owner and transfers:
            # Infer initial holder from earliest acquisition/tax/grant row
            first_in = next((t.get("to") for t in transfers if t.get("to")), "")
            owner = first_in
        out_sum = 0.0
        out_rows = []
        for t in transfers:
            ttype = (t.get("type") or "").lower()
            amt = t.get("measure")
            if ttype in OUT_TRANSFER_TYPES and isinstance(amt, (int, float)) and amt > 0:
                if not owner or t.get("from") == owner:
                    out_sum += float(amt)
                    out_rows.append(t)
        rem = round(float(total) - out_sum, 2)
        if 0 < out_sum < float(total) and rem > 0 and not p.get("remainder_explained"):
            remainders.append({
                "parcel_id": p.get("id", "?"),
                "label": p.get("label", ""),
                "owner": owner or "?",
                "total": total,
                "conveyed": round(out_sum, 2) if out_sum % 1 else int(out_sum),
                "remainder": rem if rem % 1 else int(rem),
                "unit": p.get("unit") or ledger.get("measure_unit") or "units",
            })
    return remainders


def validate_ledger(path, project_dir=None, tree_recs=None, known_files=None):
    """Validate one community ledger JSON. Returns (errors, warnings, data_or_none)."""
    proj = project_dir or cfg.PROJECT_DIR
    errors = []
    warnings = []
    rel = os.path.relpath(path, proj).replace(os.sep, "/")
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception as exc:
        return [f"{rel}: invalid JSON: {exc}"], [], None

    if not isinstance(data, dict):
        return [f"{rel}: top-level JSON value must be an object"], [], None

    recs = tree_recs if tree_recs is not None else P.load()
    files = known_files if known_files is not None else _known_source_paths(proj)

    def _check_id(val, ctx):
        if isinstance(val, str) and re.fullmatch(r"@[IF]\d+@", val) and val not in recs:
            errors.append(f"{rel} ({ctx}): GEDCOM ID {val} does not exist in {cfg.CONFIG['tree']}")

    def _check_cite(cval, ctx):
        if not cval:
            return
        cites = [cval] if isinstance(cval, str) else list(cval)
        for c in cites:
            for m in re.finditer(r"sources/[^\s,;()\]]+", str(c)):
                sp = m.group(0).rstrip(".:")
                if sp not in files and not os.path.exists(os.path.join(proj, sp)):
                    errors.append(f"{rel} ({ctx}): cited file {sp} not found in sources/ or manifest")

    cand_by_id = {}
    for idx, c in enumerate(data.get("candidates") or ()):
        cid = c.get("id")
        ctx = f"candidates[{idx}] {cid or '?'}"
        if not cid:
            errors.append(f"{rel} ({ctx}): candidate missing 'id'")
            continue
        if cid in cand_by_id:
            errors.append(f"{rel} ({ctx}): duplicate candidate id {cid}")
        cand_by_id[cid] = c
        _check_id(cid, ctx)
        _check_cite(c.get("signature_crops"), ctx)
        _check_cite(c.get("cites"), ctx)

    seen_parcels = set()
    for idx, p in enumerate(data.get("parcels") or ()):
        pid = p.get("id")
        ctx = f"parcels[{idx}] {pid or '?'}"
        if not pid:
            errors.append(f"{rel} ({ctx}): parcel missing 'id'")
        elif pid in seen_parcels:
            errors.append(f"{rel} ({ctx}): duplicate parcel id {pid}")
        else:
            seen_parcels.add(pid)
        _check_id(p.get("owner"), ctx)
        for tidx, t in enumerate(p.get("transfers") or ()):
            tctx = f"{ctx}.transfers[{tidx}]"
            _check_id(t.get("from"), tctx)
            _check_id(t.get("to"), tctx)
            _check_cite(t.get("cite"), tctx)
            actor = t.get("from")
            t_lit = _literacy_class(t.get("literacy", ""))
            if actor and actor in cand_by_id and t_lit and not t.get("conflict_noted"):
                c_lit = _literacy_class(cand_by_id[actor].get("literacy", ""))
                if c_lit and c_lit != t_lit:
                    warnings.append(
                        f"{rel} ({tctx}): literacy mismatch for {actor} ({cand_by_id[actor].get('name', actor)}): "
                        f"candidate is '{cand_by_id[actor].get('literacy')}' but transfer has '{t.get('literacy')}'"
                    )

    for idx, frow in enumerate(data.get("fiscal_series") or ()):
        fctx = f"fiscal_series[{idx}]"
        _check_id(frow.get("candidate_id"), fctx)
        _check_cite(frow.get("cite"), fctx)

    for idx, arow in enumerate(data.get("associates") or ()):
        actx = f"associates[{idx}]"
        _check_id(arow.get("principal"), actx)
        _check_id(arow.get("associate"), actx)
        _check_cite(arow.get("cite"), actx)

    for rem in compute_parcel_remainders(data):
        warnings.append(
            f"{rel} (parcel {rem['parcel_id']}): untraced remainder of {rem['remainder']} {rem['unit']} "
            f"({rem['total']} total - {rem['conveyed']} conveyed by {rem['owner']})"
        )

    return errors, warnings, data


def _surname_lookup_map(ledger, tree_recs):
    """Map folded surname variants and cross-linguistic skeletons to canonical community/tree surnames."""
    canon_surnames = []
    comm_slug = ledger.get("community")
    for c in cfg.CONFIG.get("communities") or ():
        if c.get("id") == comm_slug:
            for s in c.get("surnames") or ():
                if s not in canon_surnames:
                    canon_surnames.append(s)
    for cand in ledger.get("candidates") or ():
        s = cand.get("surname")
        if s and s not in canon_surnames:
            canon_surnames.append(s)

    exact_map = {}
    skel_map = {}
    groups = pw.variant_groups()
    for s in canon_surnames:
        exact_map[pw.fold(s)] = s
        for g in groups:
            if any(pw.fold(v) == pw.fold(s) for v in g):
                for v in g:
                    exact_map.setdefault(pw.fold(v), s)
        for sk in pw.cross_skeletons(s):
            skel_map.setdefault(sk, s)
    return exact_map, skel_map


def analyze_overlaps(ledger, tree_recs=None):
    """Find shared neighbors across parcels and cross-family bridges across community surnames."""
    recs = tree_recs if tree_recs is not None else P.load()
    exact_map, skel_map = _surname_lookup_map(ledger, recs)

    def _match_community_surnames(text):
        found = []
        for tok in re.findall(r"[A-ZÄÖÜ][A-Za-zäöüßÄÖÜ]{2,}", str(text)):
            ft = pw.fold(tok)
            if ft in GENERIC_NEIGHBOR_STOPWORDS:
                continue
            canon = exact_map.get(ft) or exact_map.get(ft.rstrip("s"))
            if not canon:
                for sk in pw.cross_skeletons(tok):
                    if sk in skel_map:
                        canon = skel_map[sk]
                        break
            if canon and canon not in found:
                found.append(canon)
        return found

    # 1. Shared neighbor tokens across distinct parcels
    neighbor_to_parcels = defaultdict(list)
    parcel_family_bridges = []
    for p in ledger.get("parcels") or ():
        pid = p.get("id", "?")
        plabel = p.get("label", pid)
        own_surns = set(_match_community_surnames(plabel))
        bridged = []
        for nb in p.get("neighbors") or ():
            # Key by last significant capitalized word in neighbor string
            words = [w for w in re.findall(r"[A-ZÄÖÜ][A-Za-zäöüßÄÖÜ]{2,}", str(nb))
                     if pw.fold(w) not in GENERIC_NEIGHBOR_STOPWORDS]
            if words:
                key = pw.fold(words[-1])
                if pid not in [x[0] for x in neighbor_to_parcels[key]]:
                    neighbor_to_parcels[key].append((pid, str(nb)))
            for ms in _match_community_surnames(nb):
                if ms not in own_surns and ms not in bridged:
                    bridged.append(ms)
        if bridged:
            parcel_family_bridges.append((pid, plabel, bridged))

    shared_boundaries = [
        (nb_key, plist) for nb_key, plist in sorted(neighbor_to_parcels.items()) if len(plist) >= 2
    ]

    # 2. Fiscal district multi-family clusters
    district_families = defaultdict(set)
    for frow in ledger.get("fiscal_series") or ():
        dist_key = f"{frow.get('year', '?')} {frow.get('district', '?')}"
        for ms in _match_community_surnames(frow.get("person_raw", "")):
            district_families[dist_key].add(ms)
        for nb in frow.get("neighbors") or ():
            for ms in _match_community_surnames(nb):
                district_families[dist_key].add(ms)

    multi_family_districts = [
        (dk, sorted(fams)) for dk, fams in sorted(district_families.items()) if len(fams) >= 2
    ]

    # 3. Associate / co-heir / sponsor bridges
    assoc_bridges = []
    for arow in ledger.get("associates") or ():
        blob = f"{arow.get('principal', '')} {arow.get('associate', '')} {arow.get('role', '')}"
        # Expand @I...@ names if in tree
        for m_id in re.findall(r"@I\d+@", blob):
            if m_id in recs:
                blob += " " + P.label(recs, m_id)
        fams = _match_community_surnames(blob)
        assoc_bridges.append({
            "date": arow.get("date", "?"),
            "event_type": arow.get("event_type", ""),
            "principal": arow.get("principal", ""),
            "associate": arow.get("associate", ""),
            "role": arow.get("role", ""),
            "families": fams,
        })

    return {
        "shared_boundaries": shared_boundaries,
        "parcel_family_bridges": parcel_family_bridges,
        "multi_family_districts": multi_family_districts,
        "associate_bridges": assoc_bridges,
    }


def format_summary(ledger, path_rel):
    out = []
    say = out.append
    cands = ledger.get("candidates") or []
    parcels = ledger.get("parcels") or []
    fiscal = ledger.get("fiscal_series") or []
    assocs = ledger.get("associates") or []
    anc_n = sum(1 for c in cands if c.get("status") == "ancestor")
    open_rivals = [c for c in cands if c.get("status") == "rival_open"]
    elim_rivals = [c for c in cands if c.get("status") == "rival_eliminated"]

    say(f"Community ledger: {ledger.get('name') or ledger.get('community')} ({path_rel})")
    say(f"  Candidates: {len(cands)} ({anc_n} ancestors, {len(open_rivals)} open rivals, {len(elim_rivals)} eliminated rivals)")
    say(f"  Parcels: {len(parcels)} | Fiscal rows: {len(fiscal)} | Associate/co-heir entries: {len(assocs)}")

    rems = compute_parcel_remainders(ledger)
    if rems:
        say("  Untraced parcel remainders (high-priority local land follow-ups):")
        for r in rems:
            say(f"    - {r['parcel_id']} ({r['label']}): {r['total']} {r['unit']} - {r['conveyed']} conveyed "
                f"= {r['remainder']} {r['unit']} still untraced")
    if open_rivals:
        say("  Open homonym rivals still requiring elimination or separation:")
        for rc in open_rivals:
            dec = "; ".join(rc.get("deciding_records") or ()) or "none listed"
            say(f"    - {rc.get('id')} {rc.get('name')} ({rc.get('residence', '?')}, literacy={rc.get('literacy', '?')}): "
                f"decider: {dec}")
    return "\n".join(out)


def format_homonyms(ledger, surname_filter=None):
    cands = ledger.get("candidates") or []
    groups = pw.variant_groups()
    target_folds = None
    if surname_filter:
        target_folds = {pw.fold(surname_filter)}
        for g in groups:
            if any(pw.fold(v) == pw.fold(surname_filter) for v in g):
                target_folds.update(pw.fold(v) for v in g)

    by_surn = defaultdict(list)
    for c in cands:
        s = c.get("surname") or (c.get("name", "?").split()[-1] if c.get("name") else "?")
        if target_folds and pw.fold(s) not in target_folds:
            continue
        by_surn[s].append(c)

    out = []
    for s in sorted(by_surn):
        out.append(f"Homonym matrix: {s} ({len(by_surn[s])} candidates in {ledger.get('community')})")
        for c in by_surn[s]:
            sp = ", ".join(c.get("spouses") or ()) or "unknown"
            dates = f"{c.get('birth', '?')} -> {c.get('death', '?')}"
            out.append(
                f"  [{c.get('status', '?')}] {c.get('id')} {c.get('name')} ({dates}) | "
                f"res: {c.get('residence', '?')} | literacy: {c.get('literacy', '?')} | spouse(s): {sp}"
            )
            if c.get("heirs"):
                out.append("    heirs: " + "; ".join(c["heirs"]))
            if c.get("deciding_records"):
                out.append("    deciders: " + "; ".join(c["deciding_records"]))
    return "\n".join(out) if out else "No matching candidates in ledger."


def format_overlaps(ledger, tree_recs=None):
    ov = analyze_overlaps(ledger, tree_recs=tree_recs)
    out = [f"Cluster overlaps: {ledger.get('name') or ledger.get('community')}"]
    if ov["shared_boundaries"]:
        out.append("  Shared boundary neighbors across distinct parcels:")
        for nb_key, plist in ov["shared_boundaries"]:
            desc = ", ".join(f"{pid} ({raw})" for pid, raw in plist)
            out.append(f"    - '{nb_key}': {desc}")
    if ov["parcel_family_bridges"]:
        out.append("  Parcels bordering other ancestral surnames in this community:")
        for pid, plabel, fams in ov["parcel_family_bridges"]:
            out.append(f"    - {pid} ({plabel}) adjoins: {', '.join(fams)}")
    if ov["multi_family_districts"]:
        out.append("  Fiscal/tax districts grouping multiple community families:")
        for dk, fams in ov["multi_family_districts"]:
            out.append(f"    - {dk}: {', '.join(fams)}")
    if ov["associate_bridges"]:
        out.append("  Co-heir, suit, bondsman, and sponsor ties:")
        for a in ov["associate_bridges"]:
            fstr = f" [{', '.join(a['families'])}]" if a["families"] else ""
            out.append(f"    - {a['date']} ({a['event_type']}){fstr}: {a['principal']} <-> {a['associate']} ({a['role']})")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_sum = sub.add_parser("summary", help="Print summary, untraced parcel remainders, and open homonym rivals")
    p_sum.add_argument("--community", default=None)

    p_hom = sub.add_parser("homonyms", help="Print side-by-side homonym disambiguation matrix")
    p_hom.add_argument("--surname", default=None)
    p_hom.add_argument("--community", default=None)

    p_ov = sub.add_parser("overlap", help="Detect shared parcel neighbors, tax districts, and co-heir bridges")
    p_ov.add_argument("--community", default=None)

    p_chk = sub.add_parser("check", help="Validate ledger IDs, citations, literacy consistency, and parcel arithmetic")
    p_chk.add_argument("--community", default=None)

    args = ap.parse_args(argv)
    proj = cfg.PROJECT_DIR
    ledgers = discover_ledgers(proj, community=getattr(args, "community", None))

    if args.cmd == "check":
        if not ledgers:
            print("community_ledger check: 0 ledgers configured or found.")
            return 0
        recs = P.load()
        files = _known_source_paths(proj)
        all_err, all_warn = [], []
        for _slug, lpath in ledgers:
            errs, warns, _ = validate_ledger(lpath, proj, tree_recs=recs, known_files=files)
            all_err.extend(errs)
            all_warn.extend(warns)
        for e in all_err:
            print("ERROR ledger: " + e)
        for w in all_warn:
            print("NOTE ledger: " + w)
        print(f"community_ledger check: {len(ledgers)} ledger(s), {len(all_err)} error(s), {len(all_warn)} note(s)")
        return 1 if all_err else 0

    if not ledgers:
        print("community_ledger: no community ledgers found.")
        return 0

    recs = P.load() if args.cmd == "overlap" else None
    blocks = []
    for _slug, lpath in ledgers:
        with open(lpath, encoding="utf-8") as fh:
            data = json.load(fh)
        rel = os.path.relpath(lpath, proj).replace(os.sep, "/")
        if args.cmd == "summary":
            blocks.append(format_summary(data, rel))
        elif args.cmd == "homonyms":
            blocks.append(format_homonyms(data, surname_filter=args.surname))
        elif args.cmd == "overlap":
            blocks.append(format_overlaps(data, tree_recs=recs))
    print("\n\n".join(b for b in blocks if b))
    return 0


if __name__ == "__main__":
    sys.exit(main())
