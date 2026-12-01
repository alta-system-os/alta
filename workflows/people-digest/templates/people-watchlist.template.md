# People watch list

People the owner wants to follow closely for the "Networking" section of the morning brief
(read by `~/.local/bin/people-digest.py`). One row per person.

- name: as it appears in WhatsApp (contact name), or any part of it that is unique.
- relation: friend, family, client, partner, mentor...
- channels: comma-separated, e.g. `whatsapp:<number with country code>, instagram:@handle, x:@handle, facebook:profile`.
  A WhatsApp number makes matching exact (otherwise the name is matched).
- why: why this person matters / what to watch for (shown next to suggestions).

Social collection settings (read by the social collect automation, the owner's own signed-in browser profile, read-only):

- instagram_stories: off   (on = open stories of listed people; the person SEES the view)
- facebook_birthdays: on   (read today's birthdays page, names only)
- x_account:   (owner's X handle, signed-in account expected on x.com)
- instagram_account:   (owner's Instagram username)
- facebook_account:   (owner's name shown on the signed-in Facebook profile)

While the table is empty, the digest falls back to the most active two-way 1:1 WhatsApp
contacts of the last 60 days, marked "(auto)". Group messages are only read for people listed here.

| name | relation | channels | why |
|------|----------|----------|-----|
