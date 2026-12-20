//! Расписание NPC для Academy Life 0.983. Время задано в игровых минутах.

mod ffi;
mod runtime;
mod schedule;
mod school;
mod sleep;
mod time;

pub use ffi::{ap_batch_v1, ap_init};
