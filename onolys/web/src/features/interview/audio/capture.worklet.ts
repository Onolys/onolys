/// <reference lib="webworker" />
// AudioWorklet: mic (context rate) -> 16 kHz mono PCM16 frames, posted as ArrayBuffer.
import { CaptureFramer } from "./dsp";

declare const sampleRate: number;
/** Declare the browser-provided worklet base with the message port used to send frames out. */
declare class AudioWorkletProcessor {
  readonly port: MessagePort;
}
declare function registerProcessor(name: string, ctor: new () => AudioWorkletProcessor): void;

/** Frame microphone input as 16 kHz mono PCM and transfer each buffer to the main thread. */
class Capture extends AudioWorkletProcessor {
  private readonly framer = new CaptureFramer(sampleRate, (frame) => this.port.postMessage(frame.buffer, [frame.buffer]));
  /** Feed the first input channel into the framer and keep the worklet running during gaps. */
  process(inputs: Float32Array[][]): boolean {
    const ch = inputs[0]?.[0];
    if (ch) this.framer.push(ch);
    return true;
  }
}
registerProcessor("capture", Capture);
