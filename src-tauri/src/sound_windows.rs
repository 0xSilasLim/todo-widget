use super::CHIME;
use std::{ffi::c_void, ptr};

const SND_ASYNC: u32 = 0x0001;
const SND_NODEFAULT: u32 = 0x0002;
const SND_MEMORY: u32 = 0x0004;

#[link(name = "winmm")]
unsafe extern "system" {
    fn PlaySoundW(sound: *const u16, module: *mut c_void, flags: u32) -> i32;
}

pub(super) fn play() -> Result<(), String> {
    // SAFETY: SND_MEMORY interprets the pointer as a WAV buffer, not UTF-16.
    // Its immutable buffer lives for the entire asynchronous playback.
    let started = unsafe {
        PlaySoundW(
            CHIME.as_ptr().cast(),
            ptr::null_mut(),
            SND_ASYNC | SND_MEMORY | SND_NODEFAULT,
        )
    };
    if started == 0 {
        return Err("无法播放提醒提示音，请检查音频设备是否可用。".into());
    }
    Ok(())
}
