# From Fourier Series to Webpage Displacement Fields: A Step-by-Step Derivation of Phase Correlation

This document expands on [displacement evaluation](DISPLACEMENT.md). The corresponding implementation is [displacement.py](displacement.py), especially `phase`, `estimate`, and `consensus`. This document is self-contained.

**The question.** A screenshot contains a heading. We do not know its text, font, or border; we only have two grayscale images. If the heading moved 12 pixels to the right and 7 pixels up, can we read $(12,-7)$ directly from two arrays of brightness values?

First, here are three summary statements; each is proved below.

1. Write a row of brightness values as a sum of sines and cosines. When the row is shifted, each wave rotates by an angle proportional to the product of frequency and shift.
2. Multiply the two complex coefficients at the same frequency, conjugate one of them, and divide by the product's magnitude. This cancels the original image's phase and amplitude and leaves only the rotation caused by the shift.
3. For each candidate shift, undo the per-frequency rotations. If the guess is right, all directions agree. If the guess is wrong, under ideal conditions they cancel exactly. **The inverse discrete Fourier transform computes the score of every candidate shift in one pass.**

Only trigonometric identities, complex multiplication, geometric series, and finite sums are needed. There is no complex integration, analytic continuation, measure theory, or need to prove continuous Fourier inversion first. Sections 1–6 derive the one-dimensional case, Sections 7–10 move to images and OpenCV, and Sections 11–13 explain evaluation and reproduction experiments.

## 1. Start with one wave: why position is hidden in phase

Take a horizontal row of the screenshot, with horizontal coordinate $x$ in pixels and vertical coordinate representing brightness. Assume first that it is a wave with period 8 pixels:

$$
f(x)=128+60\cos\left(\frac{2\pi}{8}x+\varphi\right).
$$

128 is the average brightness, 60 is the amplitude, and the angle increases by $\pi/4$ per pixel. After shifting 2 pixels to the right, position $x$ sees the original brightness at $x-2$, so

$$
g(x)=f(x-2)=128+60\cos\left(\frac{2\pi}{8}x+\varphi-\frac{\pi}{2}\right).
$$

There is an easy sign to get backwards. Set $\varphi=0$: the original peak is at $x=0$, and now $g(2)=f(0)$, so the peak is on the right; **a right shift corresponds to a negative phase change**.

If there are $k$ complete cycles in an interval of length $N$, the angular frequency is $\omega_k=2\pi k/N$ radians per pixel. A right shift of $d$ pixels gives the phase difference

$$
\Delta\varphi_k=-\omega_k d \pmod{2\pi}.
$$

Can we just divide? If $N=8,k=2$, the period is 4, so shifts of 1 and 5 give exactly the same result. Observing $-\pi/2$ solves

$$
-\frac{\pi}{2}=-\frac{\pi}{2}d+2\pi m,\quad m\in\mathbb Z,
\qquad d=1+4m.
$$

A single wave gives a family of candidates. The constant term $k=0$ is unchanged by any shift and gives no localization at all. Webpages contain strokes, boundaries, and whitespace of varying widths simultaneously, so the problem becomes: how can many waves together determine one position?

## 2. From the familiar Fourier series to finitely many pixels

### 2.1 Complex numbers simply package a pair of real coefficients

Let $\mathrm i^2=-1$. Splitting the power series of the exponential into even and odd terms gives

$$
e^{\mathrm i\theta}
=\left(1-\frac{\theta^2}{2!}+\cdots\right)
+\mathrm i\left(\theta-\frac{\theta^3}{3!}+\cdots\right)
=\cos\theta+\mathrm i\sin\theta.
$$

Thus a unit complex number can be drawn as an arrow of length 1 and direction $\theta$ in the plane. Multiplication adds angles, and conjugation flips the angle's sign. If $z=a+\mathrm i b$, then $z\overline z=a^2+b^2=|z|^2$. All complex operations below rely only on these properties.

Start from the real Fourier series with period $T$, and let $\omega_0=2\pi/T$. Using Euler's formula,

$$
a_k\cos(k\omega_0 x)+b_k\sin(k\omega_0 x)
=\frac{a_k-\mathrm i b_k}{2}e^{\mathrm i k\omega_0 x}
+\frac{a_k+\mathrm i b_k}{2}e^{-\mathrm i k\omega_0 x}.
$$

Positive and negative frequencies appear in conjugate pairs, so their sum is real. The original series can be written as

$$
f(x)\sim\sum_{k\in\mathbb Z} c_k e^{2\pi\mathrm i kx/T},
\qquad
c_k=\frac1T\int_0^T f(x)e^{-2\pi\mathrm i kx/T}\,dx.
$$

Why does coefficient extraction use a negative sign? Multiplying wave $j$ by the conjugate of wave $k$ changes the frequency to $j-k$. Averaging over one full period gives

$$
\frac1T\int_0^T e^{2\pi\mathrm i(j-k)x/T}\,dx
=\begin{cases}1,&j=k,\\0,&j\ne k.\end{cases}
$$

For $j\ne k$, substituting the original function directly makes the difference of the limits proportional to $e^{2\pi\mathrm i(j-k)}-1=0$. Thus multiplying by the conjugate and averaging isolates one frequency. We now move this operation to finitely many pixels.

### 2.2 Replace the integral with a sum for intuition

Sample at $x_n=nT/N$ with step $T/N$, and let $f[n]=f(x_n)$. Approximating the integral with left-endpoint rectangles,

$$
c_k\approx\frac1T\sum_{n=0}^{N-1} f[n]e^{-2\pi\mathrm i kn/N}\frac TN
=\frac1N\sum_{n=0}^{N-1} f[n]e^{-2\pi\mathrm i kn/N}.
$$

Write the sum on the right as $F[k]$; this is the discrete Fourier transform (DFT) under the common convention. For example, $F[0]$ is the sum of brightness values, and $F[0]/N$ is the mean.

Two things must be kept distinct here. Estimating the integral of an unknown continuous function from finitely many points introduces approximation error. Given these $N$ values, however, decomposing them into $N$ discrete waves and recombining them can **reconstruct every sample exactly**. The next section proves this without assuming the original image is smoothly interpolatable.

### 2.3 Why only N frequencies are needed

Because $n$ is an integer,

$$
e^{2\pi\mathrm i(k+N)n/N}=e^{2\pi\mathrm i kn/N}e^{2\pi\mathrm i n}
=e^{2\pi\mathrm i kn/N}.
$$

At integer pixels, $k+N$ and $k$ are the same column. It is enough to take $0,\ldots,N-1$. For example, when $N=8$, index 7 is equivalent to $-1$. Together with index 1 it describes one real wave. The spectrum of a real image has conjugate symmetry $F[(-k)\bmod N]=\overline{F[k]}$, obtained directly by taking the conjugate of the definition.

**Three names.** Fourier series decompose periodic functions. The continuous Fourier transform usually integrates over the whole real line to describe continuous frequency. Here the input is a finite array, so we compute only the DFT. The FFT is an algorithm that computes the same DFT quickly; its mathematical result is identical. There is no need to study the continuous transform first.

## 3. Proving the inverse transform with two geometric sums

First define a function used twice below, with integer $m$:

$$
S_N(m)=\frac1N\sum_{k=0}^{N-1}e^{2\pi\mathrm i km/N}.
$$

Let $q=e^{2\pi\mathrm i m/N}$. If $m$ is a multiple of $N$, then $q=1$ and every term equals 1. Otherwise $q\ne1$ and $q^N=e^{2\pi\mathrm i m}=1$, so

$$
S_N(m)=\frac{1-q^N}{N(1-q)}=0.
$$

Putting both cases together,

$$
\boxed{S_N(m)=
\begin{cases}1,&m\equiv0\pmod N,\\0,&\text{otherwise}.\end{cases}}
$$

This is discrete orthogonality. Geometrically, the arrows either all point to the right, or traverse the unit circle uniformly for an integer number of turns and sum to zero.

Now write the forward transform and the inverse transform to be verified:

$$
F[k]=\sum_{n=0}^{N-1}f[n]e^{-2\pi\mathrm i kn/N},
\qquad
\tilde f[t]=\frac1N\sum_{k=0}^{N-1}F[k]e^{2\pi\mathrm i kt/N}.
$$

Substitute the left expression into the right and interchange the two finite sums:

$$
\begin{aligned}
\tilde f[t]
&=\frac1N\sum_{k=0}^{N-1}\sum_{n=0}^{N-1}
f[n]e^{-2\pi\mathrm i kn/N}e^{2\pi\mathrm i kt/N}\\
&=\sum_{n=0}^{N-1}f[n]\underbrace{\frac1N\sum_{k=0}^{N-1}
e^{2\pi\mathrm i k(t-n)/N}}_{S_N(t-n)}\\
&=f[t].
\end{aligned}
$$

Because both $t$ and $n$ lie in $0,\ldots,N-1$, the bracketed sum is 1 only when $t=n$. This proof holds for any array, even if the pixels have no pattern at all.

## 4. How the shift theorem separates image content from position

Let the reference row be $f$ and the generated row be $g$. First use the ideal model: shift right by integer $d$, with pixels crossing the right edge wrapping to the left,

$$
g[n]=f[(n-d)\bmod N].
$$

For example, $[a,b,c,d_0,e]$ shifted right by 2 becomes $[d_0,e,a,b,c]$. Below we omit the modulo in cyclic indices. Substituting into the definition,

$$
\begin{aligned}
G[k]&=\sum_{n=0}^{N-1}f[n-d]e^{-2\pi\mathrm i kn/N}\\
&=\sum_{m=-d}^{N-1-d}f[m]e^{-2\pi\mathrm i k(m+d)/N}\\
&=e^{-2\pi\mathrm i kd/N}\sum_{m=0}^{N-1}f[m]e^{-2\pi\mathrm i km/N}\\
&=e^{-2\pi\mathrm i kd/N}F[k].
\end{aligned}
$$

The summation range can be changed in the third step because $f[m]$ is periodically extended and the exponential is also periodic with period $N$. Any $N$ consecutive terms visit every residue exactly once. This step also points to where real crops violate the ideal derivation.

Let $F[k]=A_k e^{\mathrm i\theta_k}$; then

$$
G[k]=A_k e^{\mathrm i(\theta_k-2\pi kd/N)}.
$$

Looking only at the magnitude of the two spectra shows the same $A_k$. To find position, the rotation angle must be preserved. Directly subtracting phases runs into the jump between $-\pi$ and $\pi$. For example, moving from $179^\circ$ to $-179^\circ$ gives $-358^\circ$ by direct subtraction, while the equivalent small angle is $2^\circ$. The multiplication below handles this equivalence automatically.

## 5. Why phase correlation produces a peak

### 5.1 Cancel the image's own phase with a conjugate

Multiply the generated spectrum by the conjugate of the reference spectrum:

$$
P[k]=G[k]\overline{F[k]}
=A_ke^{\mathrm i(\theta_k-2\pi kd/N)} A_ke^{-\mathrm i\theta_k}
=A_k^2e^{-2\pi\mathrm i kd/N}.
$$

The image's original phase is gone, but frequency magnitude remains. For $|P[k]|>0$, divide by the magnitude:

$$
\boxed{R[k]=\frac{P[k]}{|P[k]|}=e^{-2\pi\mathrm i kd/N}.}
$$

This is the normalized cross-power spectrum. The phase difference remains, and every valid arrow gets length 1. If the generated image is scaled overall by a positive constant, that factor cancels as well. If only a constant is added, in the ideal unwindowed case it affects only the DC term. Local color changes, cropping, and line wraps do not enjoy such guarantees.

### 5.2 Suppose we guessed candidate shift t; how do we score it?

If the guess is a right shift by $t$, frequency $k$ should rotate by $-2\pi kt/N$. Rotate the observed arrow in the opposite direction by $2\pi kt/N$ to obtain

$$
R[k]e^{2\pi\mathrm i kt/N}=e^{2\pi\mathrm i k(t-d)/N}.
$$

When the guess is right, every term points along the positive real axis. Average them:

$$
\boxed{
r[t]=\frac1N\sum_{k=0}^{N-1}R[k]e^{2\pi\mathrm i kt/N}
=S_N(t-d).
}
$$

The left side is exactly the inverse DFT of $R$. By Section 3, the right side is 1 at $t=d\bmod N$ and 0 elsewhere. This assumes every frequency is valid. A finite array with a single 1 at one position is a discrete unit impulse; no continuous Dirac delta is needed.

**Why does the inverse-transform index become displacement?** The input to the inverse transform is now the phase difference $R[k]$ instead of the original $F[k]$. Inverse-transforming $F$ reconstructs brightness; inverse-transforming $R$ checks which shift explains these differences. The same summation formula is used; the input determines the meaning of the output.

There is also an equivalent view. Sum the squared distances between predicted and observed arrows:

$$
\begin{aligned}
E(t)&=\sum_k\left|R[k]-e^{-2\pi\mathrm i kt/N}\right|^2\\
&=\sum_k\bigl(|R[k]|^2+1\bigr)-2N\operatorname{Re}r[t].
\end{aligned}
$$

Because $|a-b|^2=|a|^2+|b|^2-2\operatorname{Re}(a\overline b)$, the first term is independent of $t$. Finding the highest peak is equivalent to finding the shift that best matches the per-frequency observations. For real images, conjugate frequency pairs cancel imaginary parts, so the theoretical score is real.

### 5.3 Why not just multiply by the conjugate and skip normalization?

That is possible and gives ordinary circular cross-correlation. Expanding $G$ and $\overline F$ and using real brightness values,

$$
\begin{aligned}
c[t]&=\frac1N\sum_k G[k]\overline{F[k]}e^{2\pi\mathrm i kt/N}\\
&=\sum_{m,n}g[m]f[n]S_N(t-m+n)\\
&=\sum_n f[n]g[n+t].
\end{aligned}
$$

This shifts the two rows by $t$ and sums their pointwise products. If $g[n]=f[n-d]$, then $c[t]=\sum_n f[n]f[n+t-d]$, which is the original image's self-similarity curve shifted by $d$. It usually also peaks at the correct position, but the peak shape depends on the image. A wide solid block still has large overlap after a small shift, so its peak can be broad.

In the frequency domain, ordinary cross-correlation weights each frequency by $A_k^2$. Phase correlation flattens these weights as much as possible, which can sharpen the ideal peak. The cost is that originally very weak frequencies, possibly mostly noise, can also have a large influence. Real libraries add numerical protection for very small denominators; mathematically, phase is undefined at zero amplitude.

## 6. Work through the whole process by hand with 8 numbers

Take a row with two adjacent bright spots. For easy calculation, restrict brightness to 0, 1, and 2:

$$
f=[2,1,0,0,0,0,0,0],\qquad
g=[0,0,2,1,0,0,0,0].
$$

Hide the answer for now and treat these as two rows with unknown correspondence. Let $z_k=e^{-2\pi\mathrm i k/8}$. Expanding the nonzero terms,

$$
F[k]=2+z_k,\qquad G[k]=2z_k^2+z_k^3=z_k^2(2+z_k).
$$

Because $|2+z_k|\ge 2-1=1$, none of the spectral values is zero. Take $k=2$ as an example: $z_2=-\mathrm i$. Computing from scratch,

$$
F[2]=2-\mathrm i,\quad G[2]=-2+\mathrm i,\quad
P[2]=(-2+\mathrm i)(2+\mathrm i)=-5,\quad R[2]=-1.
$$

For all $k$, $R[k]=z_k^2$. The table lists each frequency's contribution to two guesses. The guess $t=2$ multiplies by $e^{2\pi\mathrm i k\cdot 2/8}$; the guess $t=0$ multiplies by 1.

| $k$ | observed $R[k]$ | arrow for guess 0 | arrow for guess 2 |
|---:|---:|---:|---:|
| 0 | $1$ | $1$ | $1$ |
| 1 | $-\mathrm i$ | $-\mathrm i$ | $1$ |
| 2 | $-1$ | $-1$ | $1$ |
| 3 | $\mathrm i$ | $\mathrm i$ | $1$ |
| 4 | $1$ | $1$ | $1$ |
| 5 | $-\mathrm i$ | $-\mathrm i$ | $1$ |
| 6 | $-1$ | $-1$ | $1$ |
| 7 | $\mathrm i$ | $\mathrm i$ | $1$ |
| average | | **0** | **1** |

For guess 3, the remaining arrows are $e^{2\pi\mathrm i k/8}$, exactly the eight vertices of a regular octagon, and every arrow has an opposite partner. Computing everything gives

$$
c=[0,2,5,2,0,0,0,0],\qquad r=[0,0,1,0,0,0,0,0].
$$

The $c$ values above can be checked directly by multiplying brightness values. Shift 1 gives only $1\times2$; shift 2 gives $2\times2+1\times1$; shift 3 gives only $2\times1$. Both maxima are at index 2, and after normalization the two neighboring responses disappear.

### 6.1 If some frequencies carry no information

Suppose only frequencies in set $K$ are nonzero, and set $R[k]=0$ elsewhere. Then

$$
r[t]=\frac1N\sum_{k\in K}e^{2\pi\mathrm i k(t-d)/N}.
$$

At $t=d$ the peak height is $|K|/N$, while other positions need not be zero. For example, $[1,0,1,0,1,0,1,0]$ has nonzero terms only at $k=0,4$. After shifting right by 1,

$$
r[t]=\frac{1+(-1)^{t-1}}8.
$$

Indices 1, 3, 5, and 7 all equal $1/4$. In this example, no algorithm can distinguish the four answers from the two rows of brightness values alone. Repeated rows, regularly spaced buttons, and table grids on webpages carry similar risks. A completely constant row has only the DC term, so every position scores the same.

### 6.2 Representing left shifts

Left shift by 2 gives the same result as circular right shift by 6. Array index 6 can be interpreted as $6-8=-2$. Usually the representative with smaller absolute value is chosen. For even length, shifting half a period in either direction is exactly equivalent. This limitation comes from the circular model and cannot be removed by increasing FFT numerical precision.

## 7. From one row to an image

Let $L$ be window width, $H$ window height, $x$ point rightward, and $y$ point downward. Mathematically write $f(x,y)$; NumPy indexing is `f[y, x]`. Frequency index $k$ controls the horizontal direction, and $\ell$ controls the vertical direction.

### 7.1 A 2D transform needs only two 1D transforms

First transform each row, then each column:

$$
\begin{aligned}
A(k,y)&=\sum_{x=0}^{L-1} f(x,y)e^{-2\pi\mathrm i kx/L},\\
F(k,\ell)&=\sum_{y=0}^{H-1} A(k,y)e^{-2\pi\mathrm i\ell y/H}\\
&=\sum_{y=0}^{H-1}\sum_{x=0}^{L-1} f(x,y)
e^{-2\pi\mathrm i(kx/L+\ell y/H)}.
\end{aligned}
$$

A single 2D wave has constant phase on lines where $kx/L+\ell y/H$ is constant, so it looks like a set of parallel stripes. Looking only at vertical stripes ($\ell=0$), sliding up and down does not change them, so vertical displacement cannot be measured. A corner or a distinctive piece of text usually provides information in multiple directions.

### 7.2 Proof of the 2D peak

Suppose $g(x,y)=f(x-u,y-v)$, with circular shifts in both directions. Let $a=x-u,b=y-v$; the exponent splits as

$$
\frac{k(a+u)}L+\frac{\ell(b+v)}H
=\frac{ka}L+\frac{\ell b}H+\frac{ku}L+\frac{\ell v}H.
$$

The last two terms are independent of summation variables and factor out of the sum, so

$$
G(k,\ell)=F(k,\ell)e^{-2\pi\mathrm i(ku/L+\ell v/H)}.
$$

Exactly as in 1D, multiply by $\overline F$ and divide by magnitude. Under the ideal condition that all frequencies are valid, for candidate shift $(s,t)$,

$$
\begin{aligned}
r(s,t)
&=\frac1{LH}\sum_{k=0}^{L-1}\sum_{\ell=0}^{H-1}
e^{2\pi\mathrm i[k(s-u)/L+\ell(t-v)/H]}\\
&=\left(\frac1L\sum_k e^{2\pi\mathrm i k(s-u)/L}\right)
\left(\frac1H\sum_\ell e^{2\pi\mathrm i\ell(t-v)/H}\right)\\
&=S_L(s-u)S_H(t-v).
\end{aligned}
$$

**Both factors must equal 1.** If horizontal is right and vertical is wrong, the product is still 0. Thus the peak's column gives horizontal displacement and its row gives vertical displacement.

For example, a $320\times320$ image truly shifted right by 12 and up by 7 has an unshifted inverse-transform peak at row 313, column 12 (zero-based). Because $313-320=-7$, the returned coordinate is $(12,-7)$. To move the generated image back to the reference, apply the inverse shift $(-12,7)$. This project measures displacement; it does not move images and rescore.

### 7.3 Why FFT is useful

A window has $P=320^2=102400$ pixels. Evaluating all $P$ circular shifts with $P$ pixel products each takes about $10^{10}$ multiplications. A 2D FFT uses row/column decomposition and repeated exponential factors to achieve $O(P(\log L+\log H))$ work. Two forward transforms, per-frequency multiplication and normalization, and one inverse transform produce the entire score map. The speed advantage does not change the proof above.

## 8. Where the ideal proof breaks down

### 8.1 Crops at the same coordinates are not circular shifts

Suppose a reference row is a b c d e f g h, and we crop the middle c d e f. After the page shifts right by one cell, the same screen position shows b c d e. Circularly shifting the crop itself to the right gives f c d e. The difference comes from b entering the window. The larger the shift, the less content is usually shared.

Another case: the left sidebar is fixed while the right article moves down. The two parts do not share one $(u,v)$ at all. In the frequency domain the two parts superpose, and normalization is nonlinear, so the result may have multiple peaks or favor the more visually prominent part. A peak cannot be interpreted directly as the actual displacement of one DOM node.

### 8.2 Windowing reduces boundary artifacts but introduces approximation

The DFT treats the end and the start as neighbors. If brightness differs sharply, periodicity creates artificial edges at the seam. A common 1D Hann weight is

$$
h_N(n)=\tfrac12\left(1-\cos\frac{2\pi n}{N-1}\right)
=\sin^2\frac{\pi n}{N-1}.
$$

Weights are zero at both ends and approach 1 in the middle. OpenCV's 2D `createHanningWindow` uses

$$
w(x,y)=\sqrt{h_L(x)h_H(y)}.
$$

The same weight map multiplies both windows. Why is this only a mitigation? After 1D windowing,

$$
g_w[n]=w[n]f[n-d],\qquad f_w[n-d]=w[n-d]f[n-d].
$$

Their difference is $(w[n]-w[n-d])f[n-d]$. The weight at a location also changes when the pattern moves. Therefore, even with an exact circular shift, the windowed peak may deviate slightly from an integer position.

### 8.3 Where subpixel values come from

The orthogonality above guarantees conclusions only on the integer grid. To understand subpixel shifts, let $N=2M+1$, view the samples as a periodic trigonometric polynomial composed of frequencies $-M,\ldots,M$, and shift continuous coordinate by real $d$. Here signed frequencies are used to avoid mistaking negative frequencies for very high positive ones. Let $z=t-d$; the ideal score is

$$
r(t)=\frac1N\sum_{k=-M}^{M}e^{2\pi\mathrm i kz/N}.
$$

Let $\alpha=2\pi z/N$ and sum the geometric series starting at $-M$:

$$
r(t)=\frac{e^{-\mathrm i M\alpha}}N
\frac{1-e^{\mathrm i N\alpha}}{1-e^{\mathrm i\alpha}}
=\frac{\sin(\pi z)}{N\sin(\pi z/N)}.
$$

The last step uses $1-e^{\mathrm i a}=-2\mathrm i e^{\mathrm i a/2}\sin(a/2)$; the exponential factors cancel exactly. Take limits where the denominator is zero. As $z\to0$, the ratio approaches 1. When $d$ is non-integer, integer sample points fall on both sides of the peak, so neighboring positions also respond.

OpenCV first finds the discrete maximum, then computes a weighted centroid on a neighborhood $B$ of at most $5\times5$. Let the centered correlation map be $C$; then

$$
\hat x=\frac{\sum_B xC(x,y)}{\sum_B C(x,y)},\qquad
\hat y=\frac{\sum_B yC(x,y)}{\sum_B C(x,y)}.
$$

Suppose only horizontal positions 12 and 13 have weights 0.8 and 0.2; the centroid is 12.2. True correlation values can be negative; this is only a local estimate. Outputting decimals does not guarantee that the true error is below one pixel. The trigonometric polynomial above explains peak shape; the code does not fit this function.

## 9. Comparing this project's sign convention with OpenCV

The main text consistently uses $G\overline F$, so the inverse-transform peak directly points from reference to generated displacement. This project calls `cv2.phaseCorrelate(a, b, window)`, where `a` is the reference image and `b` is the generated image. [OpenCV 5.x source](https://github.com/opencv/opencv/blob/5.x/modules/imgproc/src/phasecorr.cpp) internally uses $F\overline G$ and flips direction at the end. For an even-sized window:

| Step | Horizontal/vertical coordinates $(x,y)$ |
|---|---|
| Actual movement | $(12,-7)$ |
| OpenCV internal reversed-spectrum peak relative to origin | $(-12,7)$ |
| Peak after `fftShift` moves zero displacement to $(160,160)$ | $(148,167)$ |
| Center minus peak coordinates | $(160-148,160-167)=(12,-7)$ |

This ignores small deviations from windowing and centroid estimation. The source also pads dimensions to FFT-friendly sizes when necessary. Let padded sizes be $L',H'$. OpenCV sums the inverse-transform peak neighborhood without scaling and divides by $L'H'$ to obtain `response`. It reflects concentration near the peak and is not a calibrated probability. **A response of 0.9 must not be read as a 90% probability of a correct match.**

The project's [phase function](displacement.py) adds three handling rules.

- If either grayscale window has standard deviation below 1, discard it. Flat regions do not provide enough localization information.
- Only candidates with response greater than 0.04 are kept. Further independent filtering follows.
- Check parity separately on the padded dimensions. If an axis length is odd, subtract 0.5 from that axis's return value. OpenCV's geometric center is half the length, while after centering zero displacement lies at integer index $\lfloor L'/2\rfloor$. For example, half of 225 is 112.5, while the zero-displacement peak is at 112. Section 12 verifies this empirically.

## 10. Technical pipeline from webpage screenshots to displacement field

~~~text
reference grayscale screenshot, generated grayscale screenshot, same viewport size
                 |
        scale proportionally to width 960
                 |
       select edge-containing sample points on reference
                 |
          take windows at the same positions in both images
                 |
             window and phase-correlate
                 |
             neighbor support check
                 |
        check for edge structure at target location
                 |
         keep displacement or mark unmeasurable
                 |
      displacement magnitude, coverage, vertical trend
~~~

### 10.1 Select positions first, then extract windows

The estimator receives already-grayscaled images of the same size. Let original width be $W$ and working width be 960. Every displacement in working-image pixels is multiplied by $W/960$ to recover source-image pixels; the same scale is used vertically. Grayscale preserves many luminance boundaries, but boundaries between different colors with equal luminance may disappear.

| Scale | Current implementation and rationale |
|---|---|
| Reference sampling grid | Cell width 80 horizontally; vertically split height into rows of about 80 pixels. Canny thresholds 40 and 110. Only cells with edge ratio at least 1.2% produce a sample point, located at the rounded mean of edge coordinates |
| Local phase window tile | Take 160 pixels in each direction around the sample point, up to $320\times320$, clipped at image edges. Both images use exactly the same coordinate range |
| Target validation | Take 20 pixels in each direction around the predicted target position, up to $40\times40$, and check whether local structure remains |

Thus the image is not partitioned into non-overlapping 320-pixel blocks. If adjacent sample points are 80 pixels apart, two full phase windows overlap by 240 pixels on that axis. Larger windows provide context, while denser sample points preserve spatial variation. The cost is that neighboring results are correlated and cannot be treated as independent statistical samples.

### 10.2 How vectors enter formal evaluation

Every local phase estimate needs spatial support. If both axis differences to a neighbor among the eight neighbors are at most 1.5% of working-image width, it gets one vote. Responses above 0.5 require at least one vote; other candidates require at least two votes. Out-of-bounds targets or target regions with less than 1% edge ratio are also rejected. An earlier template-search approach is archived.

This is a local consistency check. Multiple windows may jointly match the wrong repeated row, and edges at the target do not prove that text semantics match. It cannot uniquely infer the cause of a CSS bug from two screenshots.

## 11. Aggregating the displacement field into webpage metrics

The current primary metric is [window-normalized displacement](DISPLACEMENT.md). The following demonstrates the page-width convention of the auxiliary field `offset_pct`.

Let $M$ be the number of selected reference sample points, $A$ the final set of measurable points, and $(u_i,v_i)$ displacement in source-image pixels. First take Euclidean distance per point, then average over points:

$$
m_i=\sqrt{u_i^2+v_i^2},\quad
D_{\rm px}=\frac1{|A|}\sum_{i\in A}m_i,\quad
D_{\%}=\frac{100D_{\rm px}}W,\quad
C=\frac{|A|}{M}.
$$

Horizontal and vertical metrics average the absolute per-point horizontal/vertical displacements separately. Both are divided by width, so the same vertical displacement does not look artificially small on a long page because total height is large. Smaller $D_{\%}$ is better, but coverage $C$ must be considered at the same time. Displacement is undefined when there are no measurable points. Coverage is undefined when there are no reference sample points at all.

For example, with original width 1440 and three reliable points out of four, at $(18,-10),(0,36),(-9,4)$:

$$
D_{\rm px}=(\sqrt{424}+36+\sqrt{97})/3\approx22.147,\qquad
D_{\%}=100\times22.147/1440\approx1.538\%,\qquad C=75\%.
$$

The missing fourth point must not be recorded as zero. When comparing two methods, also compute on the intersection of both methods' measurable sets and keep each method's coverage, preventing evaluation only on the easiest region. Lower coverage may also come from style changes or rejected bad matches; it is not directly a page-missing rate.

**How to distinguish uniform offset from line-spacing accumulation?** If reference row $j$ starts at $y_j=y_0+jp$ and generated row $j$ is at $y'_j=y_0+b+j(p+\delta)$, then

$$
v_j=y'_j-y_j=b+j\delta=b+\frac{\delta}{p}(y_j-y_0).
$$

$b$ is the initial offset and $\delta$ is extra height per row. If $p=40,\delta=2$, displacement grows by 50 pixels per 1000 pixels downward. If the whole page shifts down by 30 pixels uniformly, displacement magnitude is clear but slope is zero.

For each measurement-grid row with at least two measurable points, the program takes median vertical coordinate $Y_j$ and median vertical displacement $V_j$. With at least four rows spanning half the image height, it evaluates row pairs at least 20% of image height apart:

$$
\mathrm{drift}=1000\operatorname{median}_{i<j}
\frac{V_j-V_i}{Y_j-Y_i}.
$$

This is the typical vertical displacement increment per 1000 pixels downward. Here "rows" are measurement-grid rows, not necessarily text lines. If left and right columns move up and down respectively, medians may cancel; also inspect local vectors, displacement magnitude, and P90.

## 12. Run three verification groups yourself

Run from the project root with `.venv/bin/python`. The first two groups need only NumPy. The third calls this project's phase estimator. For item-by-item comparison with the derivation, the first two groups use no window and circular shifts.

~~~python
import numpy as np

def phase_score(reference, generated):
    F = np.fft.fftn(reference)
    G = np.fft.fftn(generated)
    P = G * F.conj()
    mag = np.abs(P)
    R = np.divide(P, mag, out=np.zeros_like(P), where=mag > 1e-12)
    return np.fft.ifftn(P).real, np.fft.ifftn(R).real

# 1. Ordinary cross-correlation vs phase correlation
a = np.array([2, 1, 0, 0, 0, 0, 0, 0])
c, r = phase_score(a, np.roll(a, 2))
print(np.round(c, 6), np.round(r, 6))
np.testing.assert_allclose(c, [0, 2, 5, 2, 0, 0, 0, 0], atol=1e-10)
np.testing.assert_allclose(r, [0, 0, 1, 0, 0, 0, 0, 0], atol=1e-10)

# 2. Periodic pattern yields four tied peaks
a = np.array([1, 0] * 4)
_, r = phase_score(a, np.roll(a, 1))
print(r)
np.testing.assert_allclose(r, [0, 0.25] * 4, atol=1e-10)

# 3. Direction, windowing, and odd-size correction
import cv2
from anchorUICoder.evaluation.benchmark.displacement import phase

for n in (320, 225):
    a = np.random.default_rng(42).integers(0, 256, (n, n), dtype=np.uint8)
    for u, v in ((0, 0), (12, -7)):
        b = np.roll(a, (v, u), axis=(0, 1))
        _, r = phase_score(a, b)
        y, x = np.unravel_index(r.argmax(), r.shape)
        assert (x, y) == (u % n, v % n)
        win = cv2.createHanningWindow((n, n), cv2.CV_32F)
        raw, response = cv2.phaseCorrelate(a.astype("f"), b.astype("f"), win)
        corrected = phase(a, b)
        print(n, (u, v), (x, y), raw, corrected)
        np.testing.assert_allclose(corrected[:2], (u, v), atol=0.1)
~~~

Local measurements with OpenCV 5.1.0, rounded to four decimals:

| Window | Known shift | Raw OpenCV result | Corrected by project | response |
|---|---|---|---|---:|
| 320 | $(0,0)$ | $(0,0)$ | $(0,0)$ | 1 |
| 320 | $(12,-7)$ | $(12.0001,-6.9957)$ | $(12.0001,-6.9957)$ | 0.9596 |
| 225 | $(0,0)$ | $(0.5,0.5)$ | $(0,0)$ | 1 |
| 225 | $(12,-7)$ | $(12.5092,-6.5050)$ | $(12.0092,-7.0050)$ | 0.9362 |

This experiment only verifies mathematical signs, indices, and implementation conventions. Random texture has almost no repeated structure, and circular shifting preserves all content, making it much easier than real webpages with different fonts, line breaks, cropping, and occlusion. For a worked summary on a real webpage, see the displacement evaluation documentation in [DISPLACEMENT.md](DISPLACEMENT.md).

## 13. The one derivation line to reproduce during review

$$
\underbrace{g[n]=f[n-d]}_{\text{position shift}}
\ \Longrightarrow\
\underbrace{G[k]=F[k]e^{-2\pi\mathrm i kd/N}}_{\text{per-frequency rotation}}
\ \Longrightarrow\
\underbrace{\frac{G[k]\overline{F[k]}}{|G[k]\overline{F[k]}|}
=e^{-2\pi\mathrm i kd/N}}_{\text{keep only phase difference}}
\ \Longrightarrow\
\underbrace{r[t]=S_N(t-d)}_{\text{coherent sum at correct shift}}.
$$

The last step assumes integer circular shifts and all frequencies valid. Removing these assumptions one by one explains why real webpages need window functions, candidate filtering, auxiliary matching, and coverage. To check whether you truly understand the derivation, try answering three questions.

1. If the Fourier amplitudes of two images are identical, why can they still be tens of pixels apart? Revisit Section 4.
2. Why can one inverse transform replace trying every candidate shift one by one? Compare the candidate compensation formula in Section 5.2 with Section 3.
3. Why can a repeated list still be off by a full row even when a strong peak is measured? Revisit Section 6.1, then see the neighbor-support limitation in Section 10.2.

### Further reading

- [NumPy's DFT definition, frequency ordering, and normalization conventions](https://numpy.org/doc/stable/reference/routines.fft.html) correspond to Sections 2–3 and the reproduction experiment.
- [OpenCV's phaseCorrelate API documentation](https://docs.opencv.org/4.x/d7/df3/group__imgproc__motion.html) and the [5.x implementation source](https://github.com/opencv/opencv/blob/5.x/modules/imgproc/src/phasecorr.cpp) can be used to verify conjugation order, window function, centroid, and response.
- [Project implementation](displacement.py) and [regression tests](test_displacement.py) record engineering choices in the pipeline. [Evaluation overview](DISPLACEMENT.md) covers literature sources, real-webpage comparisons, and metric limits.
