import * as Notifications from 'expo-notifications'

const CHANNEL = 'outbox'

/** Local notifications only: nothing here needs a push service. */
export async function setupNotifications(): Promise<void> {
  Notifications.setNotificationHandler({
    handleNotification: async () => ({ shouldShowBanner: true, shouldShowList: true, shouldPlaySound: false, shouldSetBadge: false }),
  })
  await Notifications.setNotificationChannelAsync(CHANNEL, {
    name: 'Emails',
    importance: Notifications.AndroidImportance.DEFAULT,
  })
}

/** Asks once for permission to show notifications (Android 13+); safe to call again. */
export async function requestNotificationPermission(): Promise<void> {
  const { granted, canAskAgain } = await Notifications.getPermissionsAsync()
  if (!granted && canAskAgain) await Notifications.requestPermissionsAsync()
}

async function show(title: string, body: string, tag: string): Promise<void> {
  try {
    // Same identifier replaces the earlier notification, so a busy event doesn't stack them.
    await Notifications.scheduleNotificationAsync({
      identifier: tag,
      content: { title, body, ...({ channelId: CHANNEL } as object) },
      trigger: null,
    })
  } catch {
    // A notification is a courtesy; never fail a send over one.
  }
}

export const notifySent = (to: string) => show('Email sent', `Photos sent to ${to}`, `sent-${to}`)

export const notifyQueued = (waiting: number) =>
  show('Saved: will send when online', `${waiting} email${waiting === 1 ? '' : 's'} waiting`, 'queued')

/** One per account, not one per email. */
export const notifyAuth = (accountName: string, count: number) =>
  show('Sending account needs attention', `${accountName}: the login was refused (${count} email${count === 1 ? '' : 's'} waiting). Check its password in Setup.`, `auth-${accountName}`)
