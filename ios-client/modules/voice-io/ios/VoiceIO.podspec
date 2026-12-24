Pod::Spec.new do |s|
  s.name           = 'VoiceIO'
  s.version        = '1.0.0'
  s.summary        = 'Microphone, voice activity detection and playback with echo cancellation'
  s.author         = 'private'
  s.homepage       = 'https://localhost'
  s.license        = 'MIT'
  s.platforms      = { :ios => '16.4' }
  s.source         = { git: '' }
  s.static_framework = true
  s.dependency 'ExpoModulesCore'
  s.source_files = '**/*.{h,m,swift}'
end
