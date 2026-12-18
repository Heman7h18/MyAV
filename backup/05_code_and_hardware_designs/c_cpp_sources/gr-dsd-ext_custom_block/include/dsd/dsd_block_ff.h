/* -*- c++ -*- */
/*
 * Copyright 2012-2021 Clayton Smith.
 *
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

#ifndef INCLUDED_DSD_DSD_BLOCK_FF_H
#define INCLUDED_DSD_DSD_BLOCK_FF_H

#include <gnuradio/sync_decimator.h>
#include <dsd/api.h>

namespace gr {
namespace dsd {

enum dsd_frame_mode {
  dsd_FRAME_AUTO_DETECT,
  dsd_FRAME_P25_PHASE_1,
  dsd_FRAME_DSTAR,
  dsd_FRAME_NXDN48_IDAS,
  dsd_FRAME_NXDN96,
  dsd_FRAME_PROVOICE,
  dsd_FRAME_DMR_MOTOTRBO,
  dsd_FRAME_X2_TDMA
};

enum dsd_modulation_optimizations {
  dsd_MOD_AUTO_SELECT,
  dsd_MOD_C4FM,
  dsd_MOD_GFSK,
  dsd_MOD_QPSK
};

/*!
 * \brief <+description of block+>
 * \ingroup dsd
 *
 */
class DSD_API dsd_block_ff : virtual public gr::sync_decimator
{
public:
    typedef std::shared_ptr<dsd_block_ff> sptr;

    /*!
     * \brief Return a shared_ptr to a new instance of dsd::dsd_block_ff.
     *
     * To avoid accidental use of raw pointers, dsd::dsd_block_ff's
     * constructor is in a private implementation
     * class. dsd::dsd_block_ff::make is the public interface for
     * creating new instances.
     */
    static sptr make(dsd_frame_mode frame,
                     dsd_modulation_optimizations mod,
                     int uvquality,
                     bool errorbars,
                     int verbosity);

    // Added for SecureCom's decoder_framework (see
    // secuecom/decoder_framework/gr-dsd-ext) -- exposes dsd_state fields
    // that already existed internally (dsd.h's lasttg/lastsrc/nac) but
    // were never surfaced through this block's public API. Purely
    // additive: no existing method's signature changes, so this remains
    // link-compatible with anything built against the upstream header.
    virtual int last_talkgroup() const = 0;
    virtual int last_source() const = 0;
    virtual int nac() const = 0;
};

} // namespace dsd
} // namespace gr

#endif /* INCLUDED_DSD_DSD_BLOCK_FF_H */
