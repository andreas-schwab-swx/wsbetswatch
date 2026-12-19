# Copyright (C) 2026 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

# The dev logrotate container: the same rotation as the production host's
# logrotate, run once an hour over the mounted log directory; logrotate
# itself decides from its state file whether a day is due.
FROM alpine:3.23

# The service user of the rule's `su`, under the uid that owns the dev log
# files (the web container's user).
RUN apk add --no-cache logrotate \
    && addgroup -g 1000 wsbetswatch \
    && adduser -D -H -u 1000 -G wsbetswatch wsbetswatch

CMD ["sh", "-c", "install -m 644 -o root -g root /config/wsbetswatch_app /etc/logrotate.d/wsbetswatch_app && while true; do logrotate -s /var/log/wsbetswatch_app/.logrotate.status /etc/logrotate.d/wsbetswatch_app; sleep 3600; done"]
