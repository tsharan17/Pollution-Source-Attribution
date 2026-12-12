// Firebase Realtime Database that polso_bridge.py uploads to (see CLOUD_SETUP.md).
// Empty = no cloud: the page only shows live data when it is opened from the bridge on the laptop.
// This URL is public on purpose: the database rules allow anyone to READ /live, only the bridge account can WRITE.
export const CLOUD = {
  databaseURL: 'https://polso-d5891-default-rtdb.asia-southeast1.firebasedatabase.app'
};
