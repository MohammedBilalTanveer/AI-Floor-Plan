"""Authentication: email + password and Google sign-in, users and sessions in MongoDB.

Designed so further methods (e.g. email OTP) plug in as another provider on the same
user document and session machinery.
"""
