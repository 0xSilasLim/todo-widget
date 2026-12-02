use super::CHIME;
use std::{
    ffi::{c_char, c_void},
    ptr,
    ptr::NonNull,
};

#[repr(C)]
struct SampleSpec {
    format: i32,
    rate: u32,
    channels: u8,
}

#[link(name = "pulse-simple")]
unsafe extern "C" {
    fn pa_simple_new(
        server: *const c_char,
        name: *const c_char,
        direction: i32,
        device: *const c_char,
        stream_name: *const c_char,
        spec: *const SampleSpec,
        channel_map: *const c_void,
        buffer_attributes: *const c_void,
        error: *mut i32,
    ) -> *mut c_void;
    fn pa_simple_write(
        stream: *mut c_void,
        data: *const c_void,
        size: usize,
        error: *mut i32,
    ) -> i32;
    fn pa_simple_drain(stream: *mut c_void, error: *mut i32) -> i32;
    fn pa_simple_free(stream: *mut c_void);
}

struct Playback(NonNull<c_void>);

impl Drop for Playback {
    fn drop(&mut self) {
        // SAFETY: this handle was returned by pa_simple_new and is owned here.
        unsafe { pa_simple_free(self.0.as_ptr()) };
    }
}

fn playback_error(code: i32) -> String {
    format!("无法播放提醒提示音，请检查音频设备是否可用（错误 {code}）。")
}

pub(super) fn play() -> Result<(), String> {
    // The bundled WAV is tested as a 44-byte PCM header, 44.1kHz mono S16LE.
    // PipeWire on Ubuntu GNOME exposes the same PulseAudio client protocol.
    let spec = SampleSpec {
        format: 3, // PA_SAMPLE_S16LE
        rate: 44_100,
        channels: 1,
    };
    let mut error = 0;
    // SAFETY: all non-null inputs remain valid throughout the synchronous calls.
    let handle = unsafe {
        pa_simple_new(
            ptr::null(),
            c"Todo Widget".as_ptr(),
            1, // PA_STREAM_PLAYBACK
            ptr::null(),
            c"Task reminder".as_ptr(),
            &spec,
            ptr::null(),
            ptr::null(),
            &mut error,
        )
    };
    let stream = Playback(NonNull::new(handle).ok_or_else(|| playback_error(error))?);
    let pcm = &CHIME[44..];
    // Playback runs in the existing reminder worker, never on GTK's UI thread.
    // SAFETY: stream is owned above; PCM memory stays valid until write returns.
    if unsafe {
        pa_simple_write(
            stream.0.as_ptr(),
            pcm.as_ptr().cast(),
            pcm.len(),
            &mut error,
        )
    } < 0
    {
        return Err(playback_error(error));
    }
    // SAFETY: drain completes playback before the owned connection is released.
    if unsafe { pa_simple_drain(stream.0.as_ptr(), &mut error) } < 0 {
        return Err(playback_error(error));
    }
    Ok(())
}
