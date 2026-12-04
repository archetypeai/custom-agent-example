#!/usr/bin/env python3
"""Explain captured detections with the platform's interpretation agent, in serving.

    python3 explain_detections.py --state capture.json --detections results/capture/<detections>.jsonl --top 3

Copies the canonical `interpretation-agent` blueprint into the project in the state file,
packages it (once), starts a serving deployment, sends each detection as
{"request": <detection record>}, prints the explanation (`response.data.text`), and removes
the serving deployment. Stdlib only; uses custom_agent.py for the API calls.
"""
import argparse, json, os, time
import custom_agent as ca


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--state", required=True, help="state file of the capture agent (for its project)")
    p.add_argument("--detections", required=True, help="the .jsonl the capture agent's DetectionSink wrote")
    p.add_argument("--top", type=int, default=3, help="how many detections to explain")
    p.add_argument("--key", default="custom-interpretation-agent")
    p.add_argument("--save", default="results/explanations.jsonl")
    a = p.parse_args()
    ca.KEY, ca.API = ca.load_env()

    st = ca.State(a.state)
    if "project" not in st:
        raise SystemExit("no project in the state file: run the capture agent first")
    if "interp_package" not in st:
        r = ca.call("POST", "/agents/blueprints/interpretation-agent/copy",
                    {"project_id": st["project"], "blueprint_key": a.key}, ok=(400, 409))
        if "_status" in r:
            raise SystemExit(f"copy refused ({r['_status']}): {json.dumps(r.get('errors') or r)[:800]}")
        st["interp_blueprint"] = r["id"]
        st["interp_package"] = ca.call("POST", "/agents/packages", {
            "blueprint_ids": [r["id"]], "target": {"kind": "platform"}, "name": a.key})["id"]
        st.save()
    ca.log(f"interpretation agent package {st['interp_package']}")

    detections = []
    with open(a.detections) as f:
        for line in f:
            if line.strip():
                detections.append(json.loads(line))
            if len(detections) >= a.top:
                break

    def run(ses):
        out = []
        for d in detections:
            t = time.time()
            ans = ca.call("POST", f"/agents/sessions/{ses}/query", {"request": d})
            text = ((ans.get("response") or {}).get("data") or {}).get("text")
            ca.log(f"{d.get('id')} explained in {time.time() - t:.1f}s")
            print(f"\n--- {d.get('id')}\n{text or json.dumps(ans)[:800]}\n")
            out.append({"id": d.get("id"), "text": text})
        return out

    out = ca.serving(st, st["interp_package"], run)
    os.makedirs(os.path.dirname(a.save) or ".", exist_ok=True)
    with open(a.save, "w") as f:
        for r in out:
            f.write(json.dumps(r) + "\n")
    ca.log(f"explanations -> {a.save}")


if __name__ == "__main__":
    main()
