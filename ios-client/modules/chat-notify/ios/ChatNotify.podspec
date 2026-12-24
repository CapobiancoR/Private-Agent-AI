Pod::Spec.new do |s|
  s.name           = 'ChatNotify'
  s.version        = '1.0.0'
  s.summary        = 'Background time and local notification when an answer is ready'
  s.author         = 'private'
  s.homepage       = 'https://localhost'
  s.license        = 'MIT'
  s.platforms      = { :ios => '16.4' }
  s.source         = { git: '' }
  s.static_framework = true
  s.dependency 'ExpoModulesCore'
  s.source_files = '**/*.{h,m,swift}'
end
