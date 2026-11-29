"""In-app notifications (M7.2).

    events.emit()      services record an event in the change's transaction
    dispatch.py        after commit: event -> recipients -> notifications
    recipients.py      who should hear about it (same rules as the features)
    sweeper.py         retries pending events, sends deadline reminders
"""
