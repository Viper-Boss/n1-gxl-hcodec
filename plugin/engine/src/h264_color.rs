pub(crate) fn next_start_code(data: &[u8], mut offset: usize) -> Option<(usize, usize)> {
    while offset + 3 <= data.len() {
        if data[offset] == 0 && data[offset + 1] == 0 {
            if data[offset + 2] == 1 {
                return Some((offset, 3));
            }
            if offset + 4 <= data.len() && data[offset + 2] == 0 && data[offset + 3] == 1 {
                return Some((offset, 4));
            }
        }
        offset += 1;
    }
    None
}

/// Annex A limits for the Baseline stream emitted by the GXL firmware.
pub(crate) fn gxl_minimum_level(width: u32, height: u32, fps: u32, kbps: u32) -> u8 {
    let macroblocks_per_second = width.div_ceil(16) * height.div_ceil(16) * fps;
    if macroblocks_per_second > 245_760 {
        42
    } else if kbps > 20_000 {
        41
    } else {
        40
    }
}

/// Update the GXL Baseline SPS for the selected operating point and JPEG color range.
#[cfg(target_os = "linux")]
pub(crate) fn annotate_gxl_sps(
    data: &[u8],
    minimum_level: u8,
    jpeg_color: bool,
) -> Option<Vec<u8>> {
    let mut start_code = next_start_code(data, 0);
    while let Some((offset, prefix_length)) = start_code {
        let nal_start = offset + prefix_length;
        start_code = next_start_code(data, nal_start);
        let nal_end = start_code.map_or(data.len(), |(offset, _)| offset);
        let nal = &data[nal_start..nal_end];
        if matches!(nal, [header, 66, _, _, ..] if header & 0x1f == 7) {
            let mut tagged_sps = jpeg_color.then(|| tag_baseline_sps(nal)).flatten();
            if nal[3] < minimum_level {
                tagged_sps.get_or_insert_with(|| nal.to_vec())[3] = minimum_level;
            }
            let tagged_sps = tagged_sps?;
            let mut output = Vec::with_capacity(data.len() + tagged_sps.len() - nal.len());
            output.extend_from_slice(&data[..nal_start]);
            output.extend_from_slice(&tagged_sps);
            output.extend_from_slice(&data[nal_end..]);
            return Some(output);
        }
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn uses_level_42_for_the_1080p_high_frame_rate_operating_point() {
        assert_eq!(gxl_minimum_level(1920, 1080, 30, 5000), 40);
        assert_eq!(gxl_minimum_level(1280, 720, 60, 5000), 40);
        assert_eq!(gxl_minimum_level(1920, 1080, 30, 21_000), 41);
        assert_eq!(gxl_minimum_level(1920, 1080, 60, 5000), 42);

        let baseline = [0, 0, 0, 1, 0x67, 66, 0, 40, 0x80, 0, 0, 1, 0x68, 0x80];
        let raised = annotate_gxl_sps(&baseline, 42, false).unwrap();
        let mut expected = baseline;
        expected[7] = 42;
        assert_eq!(raised, expected);
        assert!(annotate_gxl_sps(&raised, 40, false).is_none());
        assert!(annotate_gxl_sps(&raised[9..], 42, false).is_none());
    }
}

#[cfg(target_os = "linux")]
fn tag_baseline_sps(nal: &[u8]) -> Option<Vec<u8>> {
    if nal.get(1) != Some(&66) {
        return None;
    }

    let mut rbsp = Vec::with_capacity(nal.len());
    let mut zeros = 0;
    for byte in nal[1..].iter().copied() {
        if zeros == 2 && byte == 3 {
            zeros = 0;
            continue;
        }
        rbsp.push(byte);
        zeros = if byte == 0 { zeros + 1 } else { 0 };
    }

    let mut sps = SpsBits {
        data: &rbsp,
        index: 24,
    };
    sps.ue()?; // seq_parameter_set_id
    sps.ue()?; // log2_max_frame_num_minus4
    match sps.ue()? {
        // pic_order_cnt_type
        0 => {
            sps.ue()?;
        } // log2_max_pic_order_cnt_lsb_minus4
        2 => {}
        _ => return None,
    }
    sps.ue()?; // max_num_ref_frames
    sps.bit()?; // gaps_in_frame_num_value_allowed_flag
    sps.ue()?; // pic_width_in_mbs_minus1
    sps.ue()?; // pic_height_in_map_units_minus1
    if !sps.bit()? {
        // frame_mbs_only_flag
        return None;
    }
    sps.bit()?; // direct_8x8_inference_flag
    if sps.bit()? {
        // frame_cropping_flag
        for _ in 0..4 {
            sps.ue()?;
        }
    }

    let vui_flag = sps.index;
    if sps.bit()? || !sps.bit()? {
        // vui_parameters_present_flag, rbsp_stop_one_bit
        return None;
    }
    while let Some(padding) = sps.bit() {
        if padding {
            return None;
        }
    }

    // Replace the absent VUI and old trailing bits without moving the SPS prefix.
    rbsp.truncate(vui_flag / 8 + 1);
    let last = rbsp.last_mut()?;
    *last &= ((0xff_u16 << (8 - vui_flag % 8)) & 0xff) as u8;
    let mut index = vui_flag;
    for (value, width) in [
        (1u8, 1),      // vui_parameters_present_flag
        (0, 2),        // aspect_ratio_info_present_flag, overscan_info_present_flag
        (0b110111, 6), // video_signal_type_present_flag, video_format=5, full range, colour description
        (2, 8),        // colour_primaries: unspecified
        (2, 8),        // transfer_characteristics: unspecified
        (6, 8),        // matrix_coefficients: SMPTE 170M (BT.601 coefficients)
        (0, 6), // remaining VUI flags (chroma location, timing, HRD, pic_struct, restrictions)
        (1, 1), // rbsp_stop_one_bit
    ] {
        for shift in (0..width).rev() {
            if index / 8 == rbsp.len() {
                rbsp.push(0);
            }
            rbsp[index / 8] |= ((value >> shift) & 1) << (7 - index % 8);
            index += 1;
        }
    }

    let mut tagged_sps = Vec::with_capacity(rbsp.len() + 1);
    tagged_sps.push(nal[0]);
    let mut zeros = 0;
    for byte in rbsp {
        if zeros == 2 && byte <= 3 {
            tagged_sps.push(3);
            zeros = 0;
        }
        tagged_sps.push(byte);
        zeros = if byte == 0 { zeros + 1 } else { 0 };
    }
    Some(tagged_sps)
}

#[cfg(target_os = "linux")]
struct SpsBits<'a> {
    data: &'a [u8],
    index: usize,
}

#[cfg(target_os = "linux")]
impl SpsBits<'_> {
    fn bit(&mut self) -> Option<bool> {
        let byte = self.data.get(self.index / 8)?;
        let bit = (byte >> (7 - self.index % 8)) & 1 != 0;
        self.index += 1;
        Some(bit)
    }

    fn ue(&mut self) -> Option<u32> {
        let mut leading = 0;
        while !self.bit()? {
            leading += 1;
            if leading == 32 {
                return None;
            }
        }
        let mut code = 1;
        for _ in 0..leading {
            code = (code << 1) | u32::from(self.bit()?);
        }
        Some(code - 1)
    }
}
