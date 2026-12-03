"use client";

import { useCallback, useEffect, useState } from "react";

export interface AudioInputDeviceOption {
  readonly deviceId: string;
  readonly label: string;
  readonly hasNativeLabel: boolean;
}

const STORAGE_KEY = "ecs.preferred_mic_device_id";

function readStoredMicId(): string {
  if (typeof window === "undefined") {
    return "";
  }
  try {
    return window.localStorage.getItem(STORAGE_KEY) ?? "";
  } catch {
    return "";
  }
}

function writeStoredMicId(deviceId: string): void {
  if (typeof window === "undefined") {
    return;
  }
  try {
    if (deviceId) {
      window.localStorage.setItem(STORAGE_KEY, deviceId);
    } else {
      window.localStorage.removeItem(STORAGE_KEY);
    }
  } catch {
    // Ignore storage quota or private browsing errors.
  }
}

/**
 * Build speech-optimized MediaTrackConstraints targeting an optional exact audioinput device.
 */
export function buildVoiceAudioConstraints(deviceId?: string): MediaTrackConstraints {
  return {
    ...(deviceId ? { deviceId: { exact: deviceId } } : {}),
    channelCount: { ideal: 1 },
    sampleRate: { ideal: 48000 },
    echoCancellation: true,
    noiseSuppression: true,
    autoGainControl: true,
  };
}

/**
 * Enumerates audioinput devices with reactive devicechange updates and localStorage persistence.
 */
export function useAudioInputDevices() {
  const [devices, setDevices] = useState<readonly AudioInputDeviceOption[]>([]);
  const [selectedDeviceId, setSelectedDeviceIdState] = useState<string>(() => readStoredMicId());
  const [isRefreshing, setIsRefreshing] = useState<boolean>(false);

  const isSupported =
    typeof navigator !== "undefined" &&
    Boolean(navigator.mediaDevices) &&
    typeof navigator.mediaDevices.enumerateDevices === "function";

  const refreshDevices = useCallback(async (): Promise<readonly AudioInputDeviceOption[]> => {
    if (
      typeof navigator === "undefined" ||
      !navigator.mediaDevices ||
      typeof navigator.mediaDevices.enumerateDevices !== "function"
    ) {
      setDevices([]);
      return [];
    }

    try {
      const allDevices = await navigator.mediaDevices.enumerateDevices();
      const audioInputs = allDevices.filter((d) => d.kind === "audioinput");
      const options: AudioInputDeviceOption[] = audioInputs.map((d, index) => {
        const trimmedLabel = d.label.trim();
        return {
          deviceId: d.deviceId,
          label: trimmedLabel || `Microfone ${index + 1} (autorize para exibir nome)`,
          hasNativeLabel: trimmedLabel.length > 0,
        };
      });

      setDevices(options);
      setSelectedDeviceIdState((prev) => {
        if (options.length === 0) {
          return prev;
        }
        if (prev && options.some((opt) => opt.deviceId === prev)) {
          return prev;
        }
        const fallbackId = options[0]?.deviceId ?? "";
        writeStoredMicId(fallbackId);
        return fallbackId;
      });
      return options;
    } catch {
      return [];
    }
  }, []);

  const selectDevice = useCallback((deviceId: string) => {
    setSelectedDeviceIdState(deviceId);
    writeStoredMicId(deviceId);
  }, []);

  const unlockDeviceLabels = useCallback(async () => {
    if (
      typeof navigator === "undefined" ||
      !navigator.mediaDevices ||
      typeof navigator.mediaDevices.getUserMedia !== "function"
    ) {
      return;
    }
    setIsRefreshing(true);
    try {
      const probeStream = await navigator.mediaDevices.getUserMedia({ audio: true });
      for (const track of probeStream.getTracks()) {
        track.stop();
      }
      await refreshDevices();
    } catch {
      await refreshDevices();
    } finally {
      setIsRefreshing(false);
    }
  }, [refreshDevices]);

  useEffect(() => {
    if (!isSupported) {
      return;
    }
    void refreshDevices();

    const mediaDevices = navigator.mediaDevices;
    const handleDeviceChange = () => {
      void refreshDevices();
    };
    if (typeof mediaDevices.addEventListener === "function") {
      mediaDevices.addEventListener("devicechange", handleDeviceChange);
      return () => {
        mediaDevices.removeEventListener("devicechange", handleDeviceChange);
      };
    }
    return undefined;
  }, [isSupported, refreshDevices]);

  const hasNativeLabels = devices.some((d) => d.hasNativeLabel);

  return {
    devices,
    selectedDeviceId,
    selectDevice,
    refreshDevices,
    unlockDeviceLabels,
    hasNativeLabels,
    isRefreshing,
    isSupported,
  } as const;
}
