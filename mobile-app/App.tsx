
import { useEffect, useState } from 'react';
import { StatusBar } from 'expo-status-bar';
import { StyleSheet, Text, View } from 'react-native';
import {
  connectToBackend,
  GestureEvent,
} from './src/websocket';

export default function App() {
  const [status, setStatus] = useState('Waiting for connection');
  const [gesture, setGesture] = useState<GestureEvent | null>(null);

  useEffect(() => {
    const socket = connectToBackend(
      '10.255.191.170',
      (event) => setGesture(event),
      (connectionStatus) => setStatus(connectionStatus)
    );

    return () => socket.close();
  }, []);

  return (
    <View style={styles.container}>
      <StatusBar style="light" />

      <Text style={styles.logo}>SignBridge AI</Text>

      <Text style={styles.subtitle}>
        Indian Sign Language to Text and Speech
      </Text>

      <View style={styles.card}>
        <Text style={styles.status}>● {status}</Text>

        <Text style={styles.heading}>Recognized Sign</Text>

        <Text style={styles.gesture}>
          {gesture ? gesture.text : '---'}
        </Text>

        <Text style={styles.description}>
          {gesture
            ? `Confidence: ${(gesture.confidence * 100).toFixed(1)}%`
            : 'Waiting for a gesture event...'}
        </Text>
      </View>

      <Text style={styles.footer}>
        Making communication easier for everyone.
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#101827',
    alignItems: 'center',
    justifyContent: 'center',
    padding: 24,
  },
  logo: {
    color: '#FFFFFF',
    fontSize: 32,
    fontWeight: 'bold',
    marginBottom: 10,
  },
  subtitle: {
    color: '#AAB7CC',
    fontSize: 15,
    textAlign: 'center',
    marginBottom: 40,
  },
  card: {
    width: '100%',
    backgroundColor: '#1E293B',
    borderRadius: 20,
    padding: 25,
    alignItems: 'center',
  },
  status: {
    color: '#FBBF24',
    fontSize: 14,
    marginBottom: 35,
  },
  heading: {
    color: '#AAB7CC',
    fontSize: 16,
  },
  gesture: {
    color: '#FFFFFF',
    fontSize: 48,
    fontWeight: 'bold',
    marginVertical: 15,
  },
  description: {
    color: '#AAB7CC',
    fontSize: 14,
    textAlign: 'center',
  },
  footer: {
    color: '#64748B',
    fontSize: 12,
    marginTop: 35,
    textAlign: 'center',
  },
});
