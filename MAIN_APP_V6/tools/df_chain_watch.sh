#!/usr/bin/env bash
# df_chain_watch.sh (2026-12-11, HemP: "I need proof of it happening in the terminal"): read-only live view of the DF chain.
# Follows the logs of every step and prints only the DF events, each tagged with where it happened:
#   MODULE  drone_df_req / terr_df_request : a downstream module detected something and asked for DF
#   GATE    df_gate                       : request waiting, AUTO / user approval, pre-emption, done
#   CORE    mon_scheduler [df]             : monitoring paused, scan, P3 (sources), P4 (AZ / EL), lost / end, monitoring resumed
#   USRP    rx_channelize_v6              : all lanes to DF, LO-share proof per lane + verdict, one-group start proof
# Also written to run_logs/df_chain_<stamp>.log. Stop with Ctrl+C. Nothing is sent anywhere.
cd "$(dirname "$0")/.." || exit 1
L=run_logs
out="$L/df_chain_$(date +%Y%m%d_%H%M%S).log"
echo "DF chain watch -> $out   (Ctrl+C stops)"
tail -n 0 -F "$L/drone_df_req.log" "$L/terr_df_request.log" "$L/df_gate.log" "$L/core.log" "$L/v6_host.log" 2>/dev/null |
awk -v out="$out" '
    /^==> .* <==$/ { f = $2; next }
    {
        tag = ""
        if (f ~ /drone_df_req|terr_df_request/) { if ($0 !~ /-> DF requests:|connected to/ && $0 ~ /request|DF|AZ|sent|serial|decod/) tag = "MODULE" }
        else if (f ~ /df_gate/) { if ($0 ~ /request #|AUTO|APPROVED|pre-empt|DONE|ENDED|REFUSED|EXPIRED|HELD|PINNED|mode |priority|back to MON/) tag = "GATE" }
        else if (f ~ /core\.log/) { if ($0 !~ /\[df\] tracking:/ && $0 ~ /\[df\] (step 1:|step 5|step 10|cycle [0-9]+ (start|end)|req_id=[0-9]+ finished|DF ACTIVE|DF idle)|MONITORING|NO SIGNAL|\) lost|no longer tracked|DF capture/) tag = "CORE" }
        else if (f ~ /v6_host/) { if ($0 ~ /mode -> DF|lo_proof|G start why=mode lanes=f/ || ($0 ~ /mode -> MON/ && indf)) tag = "USRP"; if ($0 ~ /mode -> DF/) indf = 1; if ($0 ~ /mode -> MON/) indf = 0 }
        if (tag == "") next
        line = sprintf("%s %-6s %s", strftime("%H:%M:%S"), tag, $0)
        print line; fflush()
        print line >> out; fflush(out)
    }'
