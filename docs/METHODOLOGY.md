# Methodology

## Model

Second-order equivalent circuit (2RC). $z$ is SOC, $i$ the current (discharge positive), $Q$ the capacity, $T$ the cell temperature:

$$V = U(z) - R_0(z,T)\,i - v_1 - v_2, \qquad \dot z = -\frac{i}{3600\,Q}, \qquad \dot v_j = \frac{R_j(z,T)\,i - v_j}{\tau_j}$$

The RC states are integrated exactly for a constant current within a step.

## Identification

1. **OCV.** Mean of a C/20 discharge and a C/20 charge at 25 °C, each scaled to its own charge. The mean removes most of the overvoltage and splits the hysteresis in half. Hysteresis is not modelled: the data do not separate it from slow diffusion.
2. **Pulses.** For given time constants the voltage is *linear* in $R_0, R_1, R_2$. Non-negative least squares solves that. The pair of time constants with the smallest error is taken from a grid, one pair per temperature.
   Fitted per SOC level, the time constants ran into their limits, so the data do not determine them. The best pair is still at the slow end of the grid (30 s and 700 s): the real cell relaxes more slowly than two RC elements can describe.
3. **Temperature.** One pulse test per chamber temperature. Between them, $\log R$ is interpolated. One OCV curve serves all temperatures.

**Not identified:** hysteresis, temperature dependence of the OCV, self-discharge, charge efficiency (set to 1), cell-to-cell spread.

## Filters

State $[z, v_1, v_2]$, plus a resistance factor $k$ in the adaptive EKF, plus an inverse capacity factor $c$ as an option.

**Load-dependent noise.** A model error grows with the load. The measurement variance is therefore

$$R = r_v^2 + \left(r_{rel}\,(R_0 i + v_1 + v_2)\right)^2$$

with $r_v$ = 0.4 V and $r_{rel}$ = 3. These values are far above the sensor noise. They were chosen on development cycles, because the voltage error of the model is *correlated over minutes*. A Kalman filter that expects independent errors
would trust the voltage far too much at 1 sample per second. The large value makes up for that. It also means: **the 95 % interval is tuned, not derived.**

**Offset of the current sensor** (`offset=True`). One more state $b$: the model uses $i - b$. A relative error of current gain and capacity cannot be told apart from SOC during a short drive. It is therefore not estimated, only its share in the uncertainty is carried along (Schmidt-Kalman filter, `sd_gain`).

**Observability.** SOC is visible through the slope of the OCV curve. Where the curve is flat, a voltage error of 10 mV is worth several percentage points. Resistance is visible when the current changes. At constant current, a higher resistance and a lower SOC look alike.
Capacity is visible only over a large change of SOC.

## Experiments

Sensor errors are **added to recorded signals**. These cases are "measured data with simulated errors", not recordings of bad sensors. Each case, split and metric is defined in [PROTOCOL.md](PROTOCOL.md).

Within one test the errors are strongly correlated, so thousands of samples are not thousands of independent proofs. The cycle (LG) or the cell (Oxford) is the unit for every mean.
