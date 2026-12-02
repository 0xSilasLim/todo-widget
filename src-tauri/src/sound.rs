#[cfg(target_os = "windows")]
#[path = "sound_windows.rs"]
mod platform;
#[cfg(target_os = "linux")]
#[path = "sound_linux.rs"]
mod platform;

const CHIME: &[u8] = include_bytes!("../assets/reminder.wav");

pub(crate) fn play() -> Result<(), String> {
    platform::play()?;
    #[cfg(debug_assertions)]
    eprintln!("[reminder-audio] started");
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn bundled_audio_has_two_identical_soft_chimes_separated_by_silence() {
        let u16_at = |offset| u16::from_le_bytes(CHIME[offset..offset + 2].try_into().unwrap());
        let u32_at = |offset| u32::from_le_bytes(CHIME[offset..offset + 4].try_into().unwrap());
        assert_eq!(&CHIME[..4], b"RIFF");
        assert_eq!(&CHIME[8..16], b"WAVEfmt ");
        assert_eq!(u32_at(4) as usize + 8, CHIME.len());
        assert_eq!(u32_at(16), 16);
        assert_eq!(u16_at(20), 1); // PCM
        assert_eq!(u16_at(22), 1); // Mono
        assert_eq!(u32_at(24), 44_100);
        assert_eq!(u16_at(32), 2);
        assert_eq!(u16_at(34), 16);
        assert_eq!(&CHIME[36..40], b"data");
        assert_eq!(u32_at(40) as usize, CHIME.len() - 44);
        let duration = f64::from(u32_at(40)) / f64::from(u32_at(28));
        assert!((duration - 1.35).abs() < 1.0 / 44_100.0);
        let samples: Vec<_> = CHIME[44..]
            .as_chunks::<2>()
            .0
            .iter()
            .map(|bytes| i16::from_le_bytes(*bytes))
            .collect();
        let chime_frames = 44_100 * 600 / 1000;
        let gap_frames = 44_100 * 150 / 1000;
        assert_eq!(samples.len(), chime_frames * 2 + gap_frames);
        assert_eq!(
            samples[..chime_frames],
            samples[chime_frames + gap_frames..]
        );
        assert!(samples[chime_frames..chime_frames + gap_frames]
            .iter()
            .all(|value| *value == 0));
        let peak = samples
            .iter()
            .map(|value| value.unsigned_abs())
            .max()
            .unwrap();
        assert!((1000..16000).contains(&peak));
        assert_eq!(samples[0], 0);
        assert!(samples[samples.len() - 200..]
            .iter()
            .all(|value| value.unsigned_abs() < 100));
    }

    #[test]
    #[ignore = "Audible diagnostic: requires a desktop audio output"]
    fn plays_two_short_chimes() {
        play().unwrap();
        #[cfg(target_os = "windows")]
        std::thread::sleep(std::time::Duration::from_millis(1600));
    }
}
