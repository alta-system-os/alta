# inngest-spike-keys.zsh: sourced by the spike's zsh scripts. spike_key <event-key|signing-key> prints the key to
# stdout for capture into a variable (never echo it). Store: INNGEST_SPIKE_KEYSTORE=keychain|file; unset = the file
# store when ~/.config/alta/inngest-spike/keys.env exists, else the Keychain (default; service alta-inngest).
# The file store is a fallback for a Mac whose login Keychain is locked to SSH sessions (dir 700, file 600).
SPIKE_KEYS_ENV=${INNGEST_SPIKE_KEYS_ENV:-$HOME/.config/alta/inngest-spike/keys.env}
spike_keystore() {
  if [[ -n ${INNGEST_SPIKE_KEYSTORE:-} ]]; then print -r -- $INNGEST_SPIKE_KEYSTORE
  elif [[ -f $SPIKE_KEYS_ENV ]]; then print file
  else print keychain; fi
}
spike_key() {
  if [[ $(spike_keystore) == file ]]; then
    local v; v=$(sed -n "s/^$1=//p" $SPIKE_KEYS_ENV 2>/dev/null | head -1); [[ -n $v ]] && print -r -- $v
  else
    /usr/bin/security find-generic-password -s alta-inngest -a $1 -w 2>/dev/null
  fi
}
spike_has_key() {
  if [[ $(spike_keystore) == file ]]; then grep -q "^$1=." $SPIKE_KEYS_ENV 2>/dev/null
  else /usr/bin/security find-generic-password -s alta-inngest -a $1 >/dev/null 2>&1; fi
}
