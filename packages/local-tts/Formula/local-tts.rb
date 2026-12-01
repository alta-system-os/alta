# Homebrew formula (HEAD only until the first public release). Use from a tap that carries this file:
#   brew install --HEAD local-tts
class LocalTts < Formula
  desc "Turn a long text into one audio file with a local OpenAI-compatible TTS server"
  homepage "https://github.com/alta-system-os/alta/tree/main/packages/local-tts"
  head "https://github.com/alta-system-os/alta.git", branch: "main"

  depends_on "ffmpeg"
  depends_on "jq"

  def install
    cd "packages/local-tts" do
      libexec.install "tts-synth.sh", "scripts", "config"
    end
    bin.install_symlink libexec/"tts-synth.sh" => "tts-synth"
  end

  def caveats
    <<~EOS
      Needs a local OpenAI-compatible TTS server (for example mlx-audio) on http://127.0.0.1:8791/v1.
      Optional voice config: #{libexec}/config/config.json.example -> ~/.config/local-tts/config.json
    EOS
  end

  test do
    assert_match "Usage", shell_output("#{bin}/tts-synth 2>&1", 2)
  end
end
