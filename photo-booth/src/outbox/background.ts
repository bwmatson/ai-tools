/**
 * Sends the outbox in the background, even with the app closed (WorkManager,
 * about every 15 minutes, only with a network). The task must be defined at
 * import time, before the app renders, so the root layout imports this file.
 */
import * as BackgroundTask from 'expo-background-task'
import * as TaskManager from 'expo-task-manager'
import { flushNow } from './runtime.ts'

export const OUTBOX_TASK = 'photo-booth-outbox'

TaskManager.defineTask(OUTBOX_TASK, async () => {
  try {
    await flushNow()
    return BackgroundTask.BackgroundTaskResult.Success
  } catch {
    return BackgroundTask.BackgroundTaskResult.Failed
  }
})

export async function registerBackgroundSending(): Promise<void> {
  try {
    if (!(await TaskManager.isTaskRegisteredAsync(OUTBOX_TASK))) {
      await BackgroundTask.registerTaskAsync(OUTBOX_TASK, { minimumInterval: 15 })
    }
  } catch {
    // Background work is a backstop; foreground sending doesn't depend on it.
  }
}
