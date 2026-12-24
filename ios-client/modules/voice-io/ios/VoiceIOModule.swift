import AVFoundation
import AudioToolbox
import ExpoModulesCore

public class VoiceIOModule: Module {
  private lazy var audio = VoiceAudio { [weak self] name, body in self?.sendEvent(name, body) }

  public func definition() -> ModuleDefinition {
    Name("VoiceIO")
    Events("onSpeechStart", "onUtterance", "onLevel", "onPlaybackIdle", "onError")

    AsyncFunction("requestPermission") { (promise: Promise) in
      AVAudioSession.sharedInstance().requestRecordPermission { promise.resolve($0) }
    }
    // The audio unit is created, restarted and torn down on one queue only.
    AsyncFunction("start") { (conversation: Bool) in try self.audio.start(conversation: conversation) }.runOnQueue(.main)
    AsyncFunction("snapshot") { () -> String? in self.audio.snapshot() }.runOnQueue(.main)
    AsyncFunction("diagnostics") { () -> String in self.audio.diagnostics() }.runOnQueue(.main)
    AsyncFunction("finishRecording") { () -> String? in self.audio.finishRecording() }.runOnQueue(.main)
    AsyncFunction("play") { (wav: String) in try self.audio.play(base64: wav) }.runOnQueue(.main)
    AsyncFunction("stopPlayback") { self.audio.stopPlayback() }.runOnQueue(.main)
    AsyncFunction("stop") { self.audio.stop() }.runOnQueue(.main)
    OnDestroy { self.audio.stop() }
  }
}

private struct VoiceError: LocalizedError {
  let errorDescription: String?
}

/// Microphone and speaker use the same rate, so nothing has to be converted on the phone.
private let sampleRate = 24000
private let bytesPerSecond = sampleRate * 2

private let inputCallback: AURenderCallback = { refCon, flags, time, _, frames, _ in
  Unmanaged<VoiceAudio>.fromOpaque(refCon).takeUnretainedValue().capture(flags, time, frames)
  return noErr
}

private let outputCallback: AURenderCallback = { refCon, _, _, _, frames, data in
  Unmanaged<VoiceAudio>.fromOpaque(refCon).takeUnretainedValue().render(frames, data)
  return noErr
}

/// One voice-processing audio unit for input and output: iOS removes what the speaker plays from the
/// microphone signal, so the user can talk over the assistant and interrupt it.
private final class VoiceAudio {
  private let emit: (String, [String: Any]) -> Void
  private let queue = DispatchQueue(label: "voice-io")
  private var unit: AudioUnit?

  // Main queue only.
  private var conversation = false
  private var voiceProcessing = true
  private var restarts = 0
  private var session = 0
  private var lastError = ""

  // `queue` only.
  private var chunk = [Int16]()
  private var recording = Data()
  private var preRoll = Data()
  private var speaking = false
  private var voicedTime = 0.0
  private var silentTime = 0.0
  private var noiseFloor: Float = 0.004
  private var buffers = 0
  private var peak: Float = 0
  private var peakWhilePlaying: Float = 0
  private var interruptions = 0

  // Shared with the audio thread, protected by `lock`.
  private let lock = NSLock()
  private var playback = [Int16]()
  private var playOffset = 0
  private var lastPlayed = Date.distantPast

  init(emit: @escaping (String, [String: Any]) -> Void) { self.emit = emit }

  func start(conversation: Bool) throws {
    stop()
    self.conversation = conversation
    restarts = 0
    lastError = ""
    voiceProcessing = true
    let audioSession = AVAudioSession.sharedInstance()
    // videoChat keeps echo cancellation and drives the loudspeaker louder than voiceChat.
    try audioSession.setCategory(.playAndRecord, mode: .videoChat, options: [.defaultToSpeaker, .allowBluetooth])
    try audioSession.setActive(true)
    do {
      try startUnit()
    } catch {
      lastError = error.localizedDescription
      voiceProcessing = false
      try startUnit()
    }
    watch(session)
  }

  private func check(_ status: OSStatus, _ step: String) throws {
    if status != noErr { throw VoiceError(errorDescription: "Audio not available (\(step): \(status))") }
  }

  private func startUnit() throws {
    var description = AudioComponentDescription(
      componentType: kAudioUnitType_Output,
      componentSubType: voiceProcessing ? kAudioUnitSubType_VoiceProcessingIO : kAudioUnitSubType_RemoteIO,
      componentManufacturer: kAudioUnitManufacturer_Apple, componentFlags: 0, componentFlagsMask: 0)
    guard let component = AudioComponentFindNext(nil, &description) else { throw VoiceError(errorDescription: "Audio not available") }
    var created: AudioUnit?
    try check(AudioComponentInstanceNew(component, &created), "new")
    guard let unit = created else { throw VoiceError(errorDescription: "Audio not available") }
    do {
      var enabled: UInt32 = 1
      let flagSize = UInt32(MemoryLayout<UInt32>.size)
      try check(AudioUnitSetProperty(unit, kAudioOutputUnitProperty_EnableIO, kAudioUnitScope_Input, 1, &enabled, flagSize), "input")
      try check(AudioUnitSetProperty(unit, kAudioOutputUnitProperty_EnableIO, kAudioUnitScope_Output, 0, &enabled, flagSize), "output")
      var format = AudioStreamBasicDescription(
        mSampleRate: Float64(sampleRate), mFormatID: kAudioFormatLinearPCM,
        mFormatFlags: kAudioFormatFlagIsSignedInteger | kAudioFormatFlagIsPacked,
        mBytesPerPacket: 2, mFramesPerPacket: 1, mBytesPerFrame: 2, mChannelsPerFrame: 1, mBitsPerChannel: 16, mReserved: 0)
      let formatSize = UInt32(MemoryLayout<AudioStreamBasicDescription>.size)
      try check(AudioUnitSetProperty(unit, kAudioUnitProperty_StreamFormat, kAudioUnitScope_Output, 1, &format, formatSize), "mic format")
      try check(AudioUnitSetProperty(unit, kAudioUnitProperty_StreamFormat, kAudioUnitScope_Input, 0, &format, formatSize), "speaker format")
      let me = Unmanaged.passUnretained(self).toOpaque()
      let callbackSize = UInt32(MemoryLayout<AURenderCallbackStruct>.size)
      var input = AURenderCallbackStruct(inputProc: inputCallback, inputProcRefCon: me)
      try check(AudioUnitSetProperty(unit, kAudioOutputUnitProperty_SetInputCallback, kAudioUnitScope_Global, 1, &input, callbackSize), "mic callback")
      var output = AURenderCallbackStruct(inputProc: outputCallback, inputProcRefCon: me)
      try check(AudioUnitSetProperty(unit, kAudioUnitProperty_SetRenderCallback, kAudioUnitScope_Input, 0, &output, callbackSize), "speaker callback")
      try check(AudioUnitInitialize(unit), "initialize")
      self.unit = unit
      try check(AudioOutputUnitStart(unit), "start")
    } catch {
      self.unit = nil
      AudioComponentInstanceDispose(unit)
      throw error
    }
  }

  private func stopUnit() {
    guard let unit else { return }
    AudioOutputUnitStop(unit)
    AudioUnitUninitialize(unit)
    AudioComponentInstanceDispose(unit)
    self.unit = nil
  }

  /// A microphone that delivers nothing, or only zeros, is restarted without voice processing.
  private func watch(_ id: Int) {
    DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) { [weak self] in
      guard let self, id == self.session else { return }
      let silent = self.queue.sync { self.buffers == 0 || self.peak == 0 }
      if !silent { return }
      if self.restarts >= 1 {
        self.emit("onError", ["message": "The microphone is not sending audio"])
        return
      }
      self.restarts += 1
      self.voiceProcessing = false
      self.stopUnit()
      do { try self.startUnit() } catch { self.lastError = error.localizedDescription }
      self.watch(id)
    }
  }

  func stop() {
    let wasRunning = unit != nil
    stopUnit()
    session += 1
    clearPlayback()
    queue.sync {
      chunk = []; recording = Data(); preRoll = Data(); speaking = false; voicedTime = 0; silentTime = 0
      buffers = 0; peak = 0; peakWhilePlaying = 0; interruptions = 0
    }
    if wasRunning { try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation) }
  }

  fileprivate func capture(_ flags: UnsafeMutablePointer<AudioUnitRenderActionFlags>, _ time: UnsafePointer<AudioTimeStamp>, _ frames: UInt32) {
    guard let unit, frames > 0 else { return }
    var samples = [Int16](repeating: 0, count: Int(frames))
    let status = samples.withUnsafeMutableBytes { raw -> OSStatus in
      var list = AudioBufferList(mNumberBuffers: 1, mBuffers: AudioBuffer(mNumberChannels: 1, mDataByteSize: UInt32(raw.count), mData: raw.baseAddress))
      return AudioUnitRender(unit, flags, time, 1, frames, &list)
    }
    if status != noErr { return }
    queue.async { [weak self] in
      guard let self else { return }
      self.chunk.append(contentsOf: samples)
      // Work on tenths of a second.
      if self.chunk.count >= sampleRate / 10 {
        let ready = self.chunk
        self.chunk = []
        self.process(ready)
      }
    }
  }

  fileprivate func render(_ frames: UInt32, _ data: UnsafeMutablePointer<AudioBufferList>?) {
    guard let data else { return }
    var finished = false
    for buffer in UnsafeMutableAudioBufferListPointer(data) {
      guard let out = buffer.mData?.assumingMemoryBound(to: Int16.self) else { continue }
      let wanted = min(Int(frames), Int(buffer.mDataByteSize) / 2)
      lock.lock()
      let available = min(wanted, playback.count - playOffset)
      for i in 0..<available { out[i] = playback[playOffset + i] }
      for i in available..<wanted { out[i] = 0 }
      playOffset += available
      if available > 0 { lastPlayed = Date() }
      if !playback.isEmpty && playOffset >= playback.count {
        playback = []
        playOffset = 0
        finished = true
      }
      lock.unlock()
    }
    if finished { queue.async { [weak self] in self?.emit("onPlaybackIdle", [:]) } }
  }

  private func process(_ samples: [Int16]) {
    var sum: Float = 0
    for sample in samples { let v = Float(sample) / 32768; sum += v * v }
    let rms = (sum / Float(samples.count)).squareRoot()
    let duration = Double(samples.count) / Double(sampleRate)
    buffers += 1
    peak = max(peak, rms)
    emit("onLevel", ["level": min(1, Double(rms) * 12)])
    let pcm = samples.withUnsafeBytes { Data($0) }

    if !conversation {
      if recording.count < bytesPerSecond * 120 { recording.append(pcm) }
      return
    }

    // Phrase detection. While the assistant is talking, ask for a louder and longer sound to interrupt it.
    lock.lock()
    let playing = !playback.isEmpty || Date().timeIntervalSince(lastPlayed) < 0.3
    lock.unlock()
    if playing { peakWhilePlaying = max(peakWhilePlaying, rms) }
    // Without echo cancellation the assistant would hear itself.
    if playing && !voiceProcessing { return }
    let threshold = playing ? max(0.025, noiseFloor * 4) : max(0.012, noiseFloor * 3)
    let voiced = rms > threshold
    if !speaking {
      if !voiced && !playing { noiseFloor = min(0.05, noiseFloor * 0.95 + rms * 0.05) }
      preRoll.append(pcm)
      let keep = bytesPerSecond * 6 / 10
      if preRoll.count > keep { preRoll = Data(preRoll.suffix(keep)) }
      voicedTime = voiced ? voicedTime + duration : max(0, voicedTime - duration)
      if voicedTime >= (playing ? 0.25 : 0.15) {
        speaking = true
        silentTime = 0
        recording = preRoll
        preRoll = Data()
        if playing {
          interruptions += 1
          // Go quiet at once, without waiting for the app.
          clearPlayback()
        }
        emit("onSpeechStart", [:])
      }
      return
    }
    recording.append(pcm)
    silentTime = voiced ? 0 : silentTime + duration
    if silentTime >= 0.9 || recording.count >= bytesPerSecond * 60 {
      emit("onUtterance", ["audio": wav(recording).base64EncodedString()])
      recording = Data()
      speaking = false
      voicedTime = 0
    }
  }

  func snapshot() -> String? {
    let data = queue.sync { recording }
    return data.count > bytesPerSecond / 2 ? wav(data).base64EncodedString() : nil
  }

  func finishRecording() -> String? {
    let data = queue.sync { () -> Data in recording + chunk.withUnsafeBytes { Data($0) } }
    stop()
    return data.count > bytesPerSecond / 4 ? wav(data).base64EncodedString() : nil
  }

  func diagnostics() -> String {
    let audioSession = AVAudioSession.sharedInstance()
    let input = audioSession.currentRoute.inputs.map { $0.portType.rawValue }.joined(separator: ",")
    let output = audioSession.currentRoute.outputs.map { $0.portType.rawValue }.joined(separator: ",")
    let state = queue.sync { "buffers=\(buffers) peak=\(peak) playPeak=\(peakWhilePlaying) interruptions=\(interruptions) floor=\(noiseFloor)" }
    return "mode=\(conversation ? "conversation" : "dictation") vp=\(voiceProcessing) restarts=\(restarts) rate=\(audioSession.sampleRate) volume=\(audioSession.outputVolume) in=\(input) out=\(output) \(state) error=\(lastError)"
  }

  private func wav(_ pcm: Data) -> Data {
    var header = Data()
    func text(_ s: String) { header.append(s.data(using: .ascii)!) }
    func u32(_ v: UInt32) { withUnsafeBytes(of: v.littleEndian) { header.append(contentsOf: $0) } }
    func u16(_ v: UInt16) { withUnsafeBytes(of: v.littleEndian) { header.append(contentsOf: $0) } }
    text("RIFF"); u32(UInt32(36 + pcm.count)); text("WAVEfmt "); u32(16); u16(1); u16(1)
    u32(UInt32(sampleRate)); u32(UInt32(bytesPerSecond)); u16(2); u16(16); text("data"); u32(UInt32(pcm.count))
    return header + pcm
  }

  /// Adds one WAV from the PC (24 kHz, mono, 16 bit) to what is being played.
  func play(base64: String) throws {
    guard unit != nil else { throw VoiceError(errorDescription: "Audio not available") }
    guard let data = Data(base64Encoded: base64), data.count > 44,
          let marker = data.range(of: Data("data".utf8)), marker.upperBound + 4 < data.count
    else { throw VoiceError(errorDescription: "Invalid audio") }
    let body = data.subdata(in: (marker.upperBound + 4)..<data.count)
    var samples = [Int16](repeating: 0, count: body.count / 2)
    _ = samples.withUnsafeMutableBytes { body.copyBytes(to: $0) }
    louder(&samples)
    lock.lock()
    if playOffset > 0 {
      playback.removeFirst(playOffset)
      playOffset = 0
    }
    playback.append(contentsOf: samples)
    lock.unlock()
  }

  /// Raises every sentence to full scale and rounds off the peaks, which sounds clearly louder.
  private func louder(_ samples: inout [Int16]) {
    let top = samples.reduce(0) { max($0, abs(Int($1))) }
    if top == 0 { return }
    let gain = min(8, 1.8 / (Float(top) / 32768))
    for i in samples.indices { samples[i] = Int16(tanhf(Float(samples[i]) / 32768 * gain) * 32767) }
  }

  private func clearPlayback() {
    lock.lock()
    playback = []
    playOffset = 0
    lock.unlock()
  }

  func stopPlayback() { clearPlayback() }
}
