-- v5_chdr.lua -- Wireshark / tshark dissector for the X310 <-> PC traffic of the v5 channelizer project.
-- Local only (HemP / Avgarde Systems), 2026-10-29. Read-only: it only labels what Wireshark captured.
--
-- Decodes, inside UDP:
--   RFNoC 3 CHDR (UHD 3.15, big-endian on Ethernet):
--     bits 63:62 type (0 data, 1 flow control, 2 command, 3 command response) | 61 has_time | 60 EOB / error
--     | 59:48 12-bit sequence | 47:32 packet length in bytes (header included) | 31:0 SID (src addr.ep > dst addr.ep)
--     [+ 64-bit time when has_time]
--   v5 gate packet (chan_pkt_gate.v) inside CHDR data packets:
--     W0 = {A5, ant[3:0], mode 00, ver 01, mask[15:0]}  W1 = gate frame number of the first frame
--     W2 = {seq[7:0], epoch[7:0], flags[7:0], 00}       then F frames x k words (open channels ascending),
--     each word one sample: I = bits[31:16], Q = bits[15:0], signed 16-bit
-- UDP port 49152 (X310 firmware / ZPU) is left to Wireshark.
--
-- Install (once):  mkdir -p ~/.local/lib/wireshark/plugins && cp v5/tools/wireshark/v5_chdr.lua ~/.local/lib/wireshark/plugins/
-- Or per run:      wireshark -X lua_script:v5/tools/wireshark/v5_chdr.lua -r /tmp/usrp.pcap
--                  tshark   -X lua_script:v5/tools/wireshark/v5_chdr.lua -r /tmp/usrp.pcap -V -x
-- Display filters: v5chdr   v5chdr.type == 0   v5chdr.gate.mask   v5chdr.gate.flags != 0   v5chdr.sample.ch == 5
-- Every bit: the details pane shows each field with its bit pattern (e.g. "11.. .... = Type"); in the bytes pane
-- right-click -> "...as Bits" shows the whole packet in binary.

local p = Proto("v5chdr", "RFNoC 3 CHDR + v5 gate (X310 channelizer)")

local TYPES = { [0] = "DATA", [1] = "FLOW CONTROL", [2] = "COMMAND", [3] = "COMMAND RESPONSE" }
local F = {
    hdr      = ProtoField.uint32("v5chdr.hdr", "CHDR word 0", base.HEX),
    type     = ProtoField.uint32("v5chdr.type", "Type", base.DEC, TYPES, 0xC0000000),
    has_time = ProtoField.uint32("v5chdr.has_time", "Has time", base.DEC, nil, 0x20000000),
    eob      = ProtoField.uint32("v5chdr.eob", "EOB / error", base.DEC, nil, 0x10000000),
    seq      = ProtoField.uint32("v5chdr.seq", "Sequence (12 bit)", base.DEC, nil, 0x0FFF0000),
    len      = ProtoField.uint32("v5chdr.len", "Packet length (bytes, header included)", base.DEC, nil, 0x0000FFFF),
    sid      = ProtoField.uint32("v5chdr.sid", "SID", base.HEX),
    src_addr = ProtoField.uint32("v5chdr.sid.src_addr", "Source address", base.DEC, nil, 0xFF000000),
    src_ep   = ProtoField.uint32("v5chdr.sid.src_ep", "Source endpoint", base.DEC, nil, 0x00FF0000),
    dst_addr = ProtoField.uint32("v5chdr.sid.dst_addr", "Destination address", base.DEC, nil, 0x0000FF00),
    dst_ep   = ProtoField.uint32("v5chdr.sid.dst_ep", "Destination endpoint", base.DEC, nil, 0x000000FF),
    time     = ProtoField.uint64("v5chdr.time", "Time (ticks)", base.DEC),
    word     = ProtoField.uint32("v5chdr.word", "Payload word", base.HEX),
    pad      = ProtoField.bytes("v5chdr.pad", "Padding after the CHDR length"),
    -- v5 gate
    w0       = ProtoField.uint32("v5chdr.gate.w0", "Gate W0", base.HEX),
    magic    = ProtoField.uint32("v5chdr.gate.magic", "Magic (A5)", base.HEX, nil, 0xFF000000),
    ant      = ProtoField.uint32("v5chdr.gate.ant", "Antenna", base.DEC, nil, 0x00F00000),
    mode     = ProtoField.uint32("v5chdr.gate.mode", "Mode", base.DEC, nil, 0x000C0000),
    ver      = ProtoField.uint32("v5chdr.gate.ver", "Version", base.DEC, nil, 0x00030000),
    mask     = ProtoField.uint32("v5chdr.gate.mask", "Open-channel mask", base.HEX, nil, 0x0000FFFF),
    frame0   = ProtoField.uint32("v5chdr.gate.frame0", "W1: gate frame number of the first frame", base.DEC),
    w2       = ProtoField.uint32("v5chdr.gate.w2", "Gate W2", base.HEX),
    gseq     = ProtoField.uint32("v5chdr.gate.seq", "Gate sequence", base.DEC, nil, 0xFF000000),
    epoch    = ProtoField.uint32("v5chdr.gate.epoch", "Epoch", base.DEC, nil, 0x00FF0000),
    flags    = ProtoField.uint32("v5chdr.gate.flags", "Flags", base.HEX, nil, 0x0000FF00),
    f_cap    = ProtoField.uint32("v5chdr.gate.flag.cap", "flag: capped", base.DEC, nil, 0x00000100),
    f_order  = ProtoField.uint32("v5chdr.gate.flag.order", "flag: channel-order error", base.DEC, nil, 0x00000200),
    f_drop   = ProtoField.uint32("v5chdr.gate.flag.drop", "flag: drop", base.DEC, nil, 0x00000400),
    f_disc   = ProtoField.uint32("v5chdr.gate.flag.discard", "flag: discard", base.DEC, nil, 0x00000800),
    w2low    = ProtoField.uint32("v5chdr.gate.w2low", "Reserved (must be 00)", base.HEX, nil, 0x000000FF),
    nframes  = ProtoField.uint32("v5chdr.gate.frames", "Frames in this packet"),
    k        = ProtoField.uint32("v5chdr.gate.k", "Open channels (k)"),
    frame    = ProtoField.uint32("v5chdr.gate.frame", "Gate frame"),
    s_word   = ProtoField.uint32("v5chdr.sample.word", "Sample word", base.HEX),
    s_ch     = ProtoField.uint8("v5chdr.sample.ch", "Channel"),
    s_i      = ProtoField.int16("v5chdr.sample.i", "I"),
    s_q      = ProtoField.int16("v5chdr.sample.q", "Q"),
}
local chbits = {}
for c = 0, 15 do
    chbits[c] = ProtoField.uint32("v5chdr.gate.ch" .. c, "ch " .. c .. " open", base.DEC, nil, bit32 and bit32.lshift(1, c) or (1 << c))
    F["ch" .. c] = chbits[c]
end
local fl = {}
for _, v in pairs(F) do fl[#fl + 1] = v end
p.fields = fl

local function popcount(m) local n = 0; while m > 0 do n = n + (m & 1); m = m >> 1 end; return n end
local function s16(x) if x >= 32768 then return x - 65536 end return x end

local function dissect(tvb, pinfo, tree)
    local plen = tvb:len()
    if plen < 8 then return 0 end
    local w0 = tvb(0, 4):uint()
    local L = w0 & 0xFFFF
    local typ = w0 >> 30
    if L < 8 or L > plen or plen - L >= 8 then return 0 end   -- CHDR length must match the UDP payload (8-byte padding)
    pinfo.cols.protocol = "V5CHDR"
    local t = tree:add(p, tvb(0, L), "RFNoC 3 CHDR: " .. TYPES[typ])
    local h = t:add(F.hdr, tvb(0, 4))
    h:add(F.type, tvb(0, 4)); h:add(F.has_time, tvb(0, 4)); h:add(F.eob, tvb(0, 4)); h:add(F.seq, tvb(0, 4)); h:add(F.len, tvb(0, 4))
    local sid = tvb(4, 4):uint()
    local s = t:add(F.sid, tvb(4, 4))
    s:append_text(string.format(" (%d.%d > %d.%d)", sid >> 24, (sid >> 16) & 255, (sid >> 8) & 255, sid & 255))
    s:add(F.src_addr, tvb(4, 4)); s:add(F.src_ep, tvb(4, 4)); s:add(F.dst_addr, tvb(4, 4)); s:add(F.dst_ep, tvb(4, 4))
    local off = 8
    if (w0 >> 29) & 1 == 1 then
        if L >= 16 then t:add(F.time, tvb(8, 8)) end
        off = 16
    end
    local seq = (w0 >> 16) & 0xFFF
    local info = string.format("CHDR %s seq %d len %d SID %d.%d>%d.%d", TYPES[typ], seq, L, sid >> 24, (sid >> 16) & 255,
                               (sid >> 8) & 255, sid & 255)
    local nwords = math.floor((L - off) / 4)
    local isgate = false
    if typ == 0 and nwords >= 3 then
        local g0 = tvb(off, 4):uint()
        isgate = (g0 >> 24) == 0xA5 and ((g0 >> 16) & 3) == 1 and (g0 & 0xFFFF) ~= 0
    end
    if isgate then
        local g0 = tvb(off, 4):uint(); local mask = g0 & 0xFFFF; local k = popcount(mask)
        local chans = {}
        for c = 0, 15 do if (mask >> c) & 1 == 1 then chans[#chans + 1] = c end end
        local nf = math.floor((nwords - 3) / k); local rem = (nwords - 3) % k
        local frame0 = tvb(off + 4, 4):uint(); local w2 = tvb(off + 8, 4):uint()
        local g = t:add(p, tvb(off, L - off), string.format("v5 gate packet: ant %d, ch %s, %d frame(s)%s, first gate frame %d",
                        (g0 >> 20) & 15, table.concat(chans, ","), nf, rem > 0 and string.format(" + %d word(s) SHORT", rem) or "", frame0))
        local a = g:add(F.w0, tvb(off, 4))
        a:add(F.magic, tvb(off, 4)); a:add(F.ant, tvb(off, 4)); a:add(F.mode, tvb(off, 4)); a:add(F.ver, tvb(off, 4))
        local m = a:add(F.mask, tvb(off, 4))
        for c = 0, 15 do m:add(chbits[c], tvb(off, 4)) end
        g:add(F.frame0, tvb(off + 4, 4))
        local b = g:add(F.w2, tvb(off + 8, 4))
        b:add(F.gseq, tvb(off + 8, 4)); b:add(F.epoch, tvb(off + 8, 4))
        local fb = b:add(F.flags, tvb(off + 8, 4))
        fb:add(F.f_cap, tvb(off + 8, 4)); fb:add(F.f_order, tvb(off + 8, 4)); fb:add(F.f_drop, tvb(off + 8, 4)); fb:add(F.f_disc, tvb(off + 8, 4))
        b:add(F.w2low, tvb(off + 8, 4))
        g:add(F.k, k):set_generated(); g:add(F.nframes, nf):set_generated()
        local pos = off + 12
        for f = 0, nf + (rem > 0 and 1 or 0) - 1 do
            local nw = (f < nf) and k or rem
            local ft = g:add(F.frame, tvb(pos, 4 * nw), frame0 + f)
            for j = 1, nw do
                local w = tvb(pos, 4):uint()
                local st = ft:add(F.s_word, tvb(pos, 4))
                st:append_text(string.format("  ch %d: I %d, Q %d", chans[j], s16(w >> 16), s16(w & 0xFFFF)))
                st:add(F.s_ch, chans[j]):set_generated()
                st:add(F.s_i, tvb(pos, 2)); st:add(F.s_q, tvb(pos + 2, 2))
                pos = pos + 4
            end
        end
        info = info .. string.format(" | gate ant %d ch %s F=%d frame %d gseq %d ep %d%s", (g0 >> 20) & 15, table.concat(chans, ","), nf,
                                     frame0, w2 >> 24, (w2 >> 16) & 255, ((w2 >> 8) & 255) ~= 0 and string.format(" FLAGS %02x", (w2 >> 8) & 255) or "")
    else
        for i = 0, nwords - 1 do t:add(F.word, tvb(off + 4 * i, 4)) end
    end
    if plen > L then t:add(F.pad, tvb(L, plen - L)) end
    pinfo.cols.info = info
    return plen
end

function p.dissector(tvb, pinfo, tree) return dissect(tvb, pinfo, tree) end

local function heur(tvb, pinfo, tree)
    if pinfo.src_port == 49152 or pinfo.dst_port == 49152 then return false end   -- X310 firmware link
    return dissect(tvb, pinfo, tree) > 0
end
p:register_heuristic("udp", heur)
DissectorTable.get("udp.port"):add_for_decode_as(p)
