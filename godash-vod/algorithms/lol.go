package algorithms

import (
	"math"
	"github.com/uccmisl/godash/logging"
	"fmt"
	"sort"
)

const (
	RTT_LOW         = 0.02
	SEG_DURATION    = 1.0
	CHUNK_DURATION  = 0.2
	CHUNK_IN_SEG    = SEG_DURATION / CHUNK_DURATION
	MS_IN_S         = 1000.0
	KB_IN_MB        = 1000.0
	MIN_RATE        = 1e-8
)

var (
	BITRATE = []float64{300.0, 500.0, 1000.0, 2000.0, 3000.0, 6000.0}
	SPEED   = []float64{0.9, 1.0, 1.1}
	MAX_RATE = BITRATE[len(BITRATE)-1] / KB_IN_MB
)

var Env_Config = struct {
	action_reward            float64
	smooth_penalty           float64
	rebuf_penalty            float64
	long_delay_penalty_new   float64
	chunk_in_seg             float64
	unnormal_playing_penalty float64
	speed_smooth_penalty     float64
}{
	action_reward:            1.0,
	smooth_penalty:           0.02,
	rebuf_penalty:            1.0,
	long_delay_penalty_new:   0.1,
	chunk_in_seg:             CHUNK_IN_SEG,
	unnormal_playing_penalty: 0.1,
	speed_smooth_penalty:     0.05,
}

type LolSolver struct {
	nStep                   int
	hmPreSteps              int
	tpHistory               []float64
	latencyHistory          []float64
	segDuration             float64
	chunkDuration           float64
	eta                     float64
	lookahead               int
	options                 [][]float64
	lastRate                float64
	lastSpeed               float64
	LIVEDELAY               float64
	MINPLAYBACKRATECHANGE   float64
	LIVECATCHUPPLAYBACKRATE float64
	LIVECATCHUPMINDRIFT     float64
}

func NewLolSolver(SEG_DURATION, CHUNK_DURATION float64, BITRATE []float64) *LolSolver {
	ls := &LolSolver{
		nStep:                   10,
		hmPreSteps:              5,
		segDuration:             SEG_DURATION,
		chunkDuration:           CHUNK_DURATION,
		eta:                     0.9,
		lookahead:               3,
		lastRate:                BITRATE[0] / KB_IN_MB,
		lastSpeed:               1.0,
		LIVEDELAY:               1.5,
		MINPLAYBACKRATECHANGE:   0.05,
		LIVECATCHUPPLAYBACKRATE: 0.1,
		LIVECATCHUPMINDRIFT:     0.1,
	}
	ls.options = ls.getPermutations(BITRATE)
	return ls
}

func (ls *LolSolver) Reset() {
	ls.tpHistory = nil
	ls.latencyHistory = nil
	ls.lastRate = BITRATE[0] / KB_IN_MB
	ls.lastSpeed = 1.0
}

func (ls *LolSolver) UpdateTpLatency(tp, latency float64) {
	ls.tpHistory = append(ls.tpHistory, tp)
	if len(ls.tpHistory) > ls.nStep {
		ls.tpHistory = ls.tpHistory[1:]
	}
	ls.latencyHistory = append(ls.latencyHistory, latency)
	if len(ls.latencyHistory) > ls.nStep {
		ls.latencyHistory = ls.latencyHistory[1:]
	}
}

func (ls *LolSolver) HarmonicPrediction() float64 {
	var tmp []float64
	if ls.hmPreSteps > len(ls.tpHistory) {
		tmp = ls.tpHistory
	} else {
		start := len(ls.tpHistory) - ls.hmPreSteps
		if start < 0 {
			start = 0
		}
		tmp = ls.tpHistory[start:]
	}
	if len(tmp) == 0 {
		return 0.0
	}
	sum := 0.0
	for _, tp := range tmp {
		sum += 1.0 / tp
	}
	return float64(len(tmp)) / sum
}

func (ls *LolSolver) getPermutations(arr []float64) [][]float64 {
	res := [][]float64{{}}
	for i := 0; i < ls.lookahead; i++ {
		var newRes [][]float64
		for _, pre := range res {
			for _, val := range arr {
				newComb := make([]float64, len(pre))
				copy(newComb, pre)
				newComb = append(newComb, val)
				newRes = append(newRes, newComb)
			}
		}
		res = newRes
	}
	return res
}

func (ls *LolSolver) DASHPlaybackRate(currLatency, bufferLength float64, playerState int) float64 {
	cpr := ls.LIVECATCHUPPLAYBACKRATE
	deltaLatency := currLatency - ls.LIVEDELAY
	d := deltaLatency * 5.0

	s := (cpr * 2.0) / (1.0 + math.Exp(-d))
	speed := (1.0 - cpr) + s

	if playerState == 0 || playerState == 2 {
		if bufferLength <= ls.LIVEDELAY/2.0 && deltaLatency > 0 {
			speed = 1.0
		}
	}

	if math.Abs(ls.lastSpeed-speed) <= ls.MINPLAYBACKRATECHANGE {
		speed = ls.lastSpeed
	}

	speedIdx := ls.ChooseSpeed(speed)
	return SPEED[speedIdx]
}

func (ls *LolSolver) ChooseSpeed(speed float64) int {
	minDiff := math.MaxFloat64
	idx := 0
	for i, s := range SPEED {
		diff := math.Abs(s - speed)
		if diff < minDiff {
			minDiff = diff
			idx = i
		}
	}
	return idx
}

// Updated Solve: accepts custom segDuration, chunkDuration and bitrateLevels.
func (ls *LolSolver) Solve(bufferLength, currLatency float64, playerState int, segDuration, chunkDuration float64, bitrateLevels []float64) (int, int) {
	maxReward := math.Inf(-1)
	var bestOption []float64
	var bestSpeed []float64

	// Calculate min and max bitrate based on custom bitrateLevels.
	minBitrateMbps := bitrateLevels[0] / KB_IN_MB
	maxBitrateMbps := bitrateLevels[len(bitrateLevels)-1] / KB_IN_MB

	qoeEvaluator := &QoeEvaluator{}

	// Generate permutations using custom bitrateLevels.
	options := ls.getPermutations(bitrateLevels)
	for _, option := range options {
		tmpLatency := currLatency
		tmpBuffer := bufferLength
		qoeEvaluator.SetupPerSegmentQoe(segDuration, maxBitrateMbps, minBitrateMbps, ls.lastRate, ls.lastSpeed)
		futureBandwidth := ls.eta * ls.HarmonicPrediction()
		var speeds []float64
		currentState := playerState

		for j := 0; j < ls.lookahead; j++ {
			segBitrate := option[j] / KB_IN_MB
			segSizeMbits := segDuration * segBitrate
			downloadTime := segSizeMbits / futureBandwidth

			var rebufferTime float64
			if downloadTime > tmpBuffer {
				rebufferTime = downloadTime - tmpBuffer
				tmpBuffer = chunkDuration // use custom chunkDuration
				tmpLatency += rebufferTime
				currentState = 0
			} else {
				rebufferTime = 0
				tmpBuffer -= downloadTime
				tmpBuffer += segDuration // use custom segDuration
				currentState = 1
			}

			var speed float64
			if math.Abs(tmpLatency-ls.LIVEDELAY) >= ls.LIVECATCHUPMINDRIFT {
				speed = ls.DASHPlaybackRate(tmpLatency, tmpBuffer, currentState)
			} else {
				speed = 1.0
			}
			speeds = append(speeds, speed)

			catchupDuration := segDuration - (segDuration / speed)
			futureLatency := tmpLatency - catchupDuration

			qoeEvaluator.UpdateQoE(segBitrate, rebufferTime, futureLatency, speed, rebufferTime)
			tmpLatency = futureLatency
		}

		reward := qoeEvaluator.GetPerSegmentQoe()
		if reward > maxReward {
			maxReward = reward
			bestOption = option
			bestSpeed = speeds
		}
	}

	if len(bestOption) == 0 || len(bestSpeed) == 0 {
		return 0, 0
	}

	ls.lastRate = bestOption[0]
	ls.lastSpeed = bestSpeed[0]

	// Find the index in the custom bitrateLevels (instead of the global BITRATE).
	bitrateIdx := indexOf(bitrateLevels, bestOption[0])
	speedIdx := indexOf(SPEED, bestSpeed[0])

	return bitrateIdx, speedIdx
}

func indexOf(slice []float64, val float64) int {
	for i, v := range slice {
		if v == val {
			return i
		}
	}
	return -1
}

type QoeEvaluator struct {
	voPerSegmentQoeInfo *QoeInfo
}

func (qe *QoeEvaluator) SetupPerSegmentQoe(segDur, maxBR, minBR, lastRate, lastSpeed float64) {
	qe.voPerSegmentQoeInfo = qe.CreateQoeInfo("segment", segDur, maxBR, minBR)
	qe.voPerSegmentQoeInfo.lastBitrate = lastRate
	qe.voPerSegmentQoeInfo.lastSpeed = lastSpeed
}

func (qe *QoeEvaluator) CreateQoeInfo(fragType string, fragDur, maxBR, minBR float64) *QoeInfo {
	return &QoeInfo{
		qoeType: fragType,
		weights: map[string]float64{
			"bitrateReward":        Env_Config.action_reward * Env_Config.chunk_in_seg,
			"bitrateSwitchPenalty": Env_Config.smooth_penalty,
			"rebufferPenalty":      Env_Config.rebuf_penalty,
			"latencyPenalty":       Env_Config.long_delay_penalty_new * Env_Config.chunk_in_seg,
			"playbackSpeedPenalty": Env_Config.unnormal_playing_penalty,
			"speedChangePenalty":   Env_Config.speed_smooth_penalty,
		},
	}
}

func (qe *QoeEvaluator) UpdateQoE(bitrate, rebuffer, latency, speed, rebufferTime float64) {
	logQual := math.Log(bitrate / (BITRATE[0] / KB_IN_MB))
	qe.voPerSegmentQoeInfo.bitrateWSum += qe.voPerSegmentQoeInfo.weights["bitrateReward"] * logQual

	if qe.voPerSegmentQoeInfo.lastBitrate > 0 {
		logPrev := math.Log(qe.voPerSegmentQoeInfo.lastBitrate / (BITRATE[0] / KB_IN_MB))
		diff := math.Abs(logQual - logPrev)
		qe.voPerSegmentQoeInfo.bitrateSwitchWSum += qe.voPerSegmentQoeInfo.weights["bitrateSwitchPenalty"] * diff
	}
	qe.voPerSegmentQoeInfo.lastBitrate = bitrate

	qe.voPerSegmentQoeInfo.rebufferWSum += qe.voPerSegmentQoeInfo.weights["rebufferPenalty"] * rebufferTime

	qe.voPerSegmentQoeInfo.latencyWSum += qe.voPerSegmentQoeInfo.weights["latencyPenalty"] * latency

	qe.voPerSegmentQoeInfo.playbackSpeedWSum += qe.voPerSegmentQoeInfo.weights["playbackSpeedPenalty"] * math.Abs(1.0-speed)

	if qe.voPerSegmentQoeInfo.lastSpeed > 0 {
		diff := math.Abs(speed - qe.voPerSegmentQoeInfo.lastSpeed)
		qe.voPerSegmentQoeInfo.speedChangeWSum += qe.voPerSegmentQoeInfo.weights["speedChangePenalty"] * diff
	}
	qe.voPerSegmentQoeInfo.lastSpeed = speed

	qe.voPerSegmentQoeInfo.UpdateTotal()
}

func (qe *QoeEvaluator) GetPerSegmentQoe() float64 {
	return qe.voPerSegmentQoeInfo.totalQoe
}

type QoeInfo struct {
	qoeType            string
	lastBitrate        float64
	lastSpeed          float64
	weights            map[string]float64
	bitrateWSum        float64
	bitrateSwitchWSum  float64
	rebufferWSum       float64
	latencyWSum        float64
	playbackSpeedWSum  float64
	speedChangeWSum    float64
	totalQoe           float64
}

func (qi *QoeInfo) UpdateTotal() {
	qi.totalQoe = qi.bitrateWSum - qi.bitrateSwitchWSum - qi.rebufferWSum -
		qi.latencyWSum - qi.playbackSpeedWSum - qi.speedChangeWSum
}


var lol *LolSolver
var CHECK2 int = 0

func LolAlgo(bufferLevel int, bandwithList []int, segmentDuration int, thr int, rtt int, streamSpeed int, debugFile string, debugLog bool) int {
	var bandwidthList [13]float64
	logging.DebugPrint(debugFile, debugLog, "DEBUG: ", "inside Lol")
	// Convert bandwithList (which is a slice) to the fixed-size array
	for i := 0; i < len(bandwithList); i++ {
		bandwidthList[i] = float64(bandwithList[i]) / 1000
	}
	sort.Float64s(bandwidthList[:])
	if CHECK2 == 0 {
		// Pass fixed-size array to NewL2ASolver
		lol = NewLolSolver(float64(segmentDuration/1000), float64(segmentDuration/1000), bandwidthList[:])
		CHECK2 = CHECK2 + 1
	}
	if lol == nil {
		logging.DebugPrint(debugFile, debugLog, "DEBUG: ", "NIL CHECK")
		lol = NewLolSolver(float64(segmentDuration/1000), float64(segmentDuration/1000), bandwidthList[:])
	}
	
	
	lol.UpdateTpLatency(float64(thr/1000/1000), float64(rtt/1000))
	
	
	// Call Solve with the custom parameters.
	bitrateIdx, speedIdx := lol.Solve(float64(bufferLevel/1000), float64(rtt/1000), streamSpeed, float64(segmentDuration/1000), float64(segmentDuration/1000), bandwidthList[:])
	
	// Print the selected bitrate and speed.
	//logging.DebugPrint(debugFile, debugLog, "DEBUG: ", "Selected Bitrate Index: %d (Bitrate: %.2f kbps)\n", bitrateIdx, bandwidthList[bitrateIdx])
	// fmt.Printf("Selected Bitrate Index: %d (Bitrate: %.2f kbps)\n", bitrateIdx, bandwidthList[bitrateIdx])
	fmt.Printf("Selected Speed Index: %d (Speed: %.2f)\n", speedIdx, SPEED[speedIdx])

	if CHECK2 ==1 {
		CHECK2 = CHECK2+1
		return 12
	} else {
		return 12 - int(bitrateIdx)
	}
	
}