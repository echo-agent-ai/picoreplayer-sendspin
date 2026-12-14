// This verification executable uses the production Receiver and decoder. It does
// not open a physical audio device; its receipt proves decrypted PCM delivery.
package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"log"
	"os"
	"os/signal"
	"syscall"
	"time"

	"github.com/Sendspin/sendspin-go/pkg/protocol"
	"github.com/Sendspin/sendspin-go/pkg/sendspin"
)

func main() {
	server := flag.String("server", "", "loopback peer host:port")
	securityDir := flag.String("security-dir", "", "private test identity directory")
	receipt := flag.String("receipt", "", "public PCM receipt file")
	flag.Parse()
	if err := run(*server, *securityDir, *receipt); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func run(server, securityDir, receipt string) error {
	r, err := sendspin.NewReceiver(sendspin.ReceiverConfig{
		ServerAddr: server, PlayerName: "Encrypted integration probe",
		ClientID: "probe-unused-legacy-id", BufferMs: 150,
		PreferredCodec: "pcm", MaxSampleRate: 48000, MaxBitDepth: 16,
		Security: &protocol.SecureConfig{StateDir: securityDir},
	})
	if err != nil {
		return err
	}
	defer r.Close()
	if err := r.Connect(); err != nil {
		return err
	}
	stop := make(chan os.Signal, 1)
	signal.Notify(stop, syscall.SIGINT, syscall.SIGTERM)
	defer signal.Stop(stop)
	timer := time.NewTimer(45 * time.Second)
	defer timer.Stop()
	stats := time.NewTicker(2 * time.Second)
	defer stats.Stop()
	samples := 0
	written := false
	for {
		select {
		case b := <-r.Output():
			if b.Format.SampleRate != 48000 || b.Format.Channels != 2 || b.Format.BitDepth != 16 {
				return fmt.Errorf("unexpected decoded format: %+v", b.Format)
			}
			if b.Timestamp <= 0 {
				return fmt.Errorf("missing audio timestamp")
			}
			for i, sample := range b.Samples {
				// Independent expectation: signed 16-bit ±4096 becomes the
				// SDK's left-justified 24-bit ±1048576, alternating L/R.
				want := int32(1048576)
				if i%2 != 0 {
					want = -1048576
				}
				if sample != want {
					return fmt.Errorf("PCM mismatch at sample %d: got %d want %d", samples+i, sample, want)
				}
			}
			samples += len(b.Samples)
			if samples >= 9600 && !written {
				data, err := json.Marshal(map[string]any{
					"samples": samples, "pcm_matches": true,
					"sample_rate": 48000, "channels": 2, "timestamp_us": b.Timestamp,
				})
				if err != nil {
					return err
				}
				if err = os.WriteFile(receipt+".tmp", data, 0600); err != nil {
					return err
				}
				if err = os.Rename(receipt+".tmp", receipt); err != nil {
					return err
				}
				written = true
			}
		case <-stop:
			return nil
		case <-stats.C:
			log.Printf("receiver stats: %+v", r.Stats())
		case <-r.Done():
			return fmt.Errorf("receiver disconnected")
		case <-timer.C:
			return fmt.Errorf("probe exceeded its bounded verification window")
		}
	}
}
