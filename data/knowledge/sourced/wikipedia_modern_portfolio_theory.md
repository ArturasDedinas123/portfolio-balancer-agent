<!-- source: https://en.wikipedia.org/wiki/Modern_portfolio_theory
license: CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/)
retrieved: 2026-06-29 -->

> Source: [Wikipedia — Modern portfolio theory](https://en.wikipedia.org/wiki/Modern_portfolio_theory) · License: **CC BY-SA 4.0** · Retrieved: 2026-06-29.
> Plain-text extract, adapted under CC BY-SA 4.0. Educational concepts only.

# Modern portfolio theory

Modern portfolio theory (MPT), or mean-variance analysis, is a mathematical framework for assembling a portfolio of assets such that the expected return is maximized for a given level of risk. It is a formalization and extension of diversification in investing, the idea that owning different kinds of financial assets is less risky than owning only one type. Its key insight is that an asset's risk and return should not be assessed by itself, but by how it contributes to a portfolio's overall risk and return. The variance of return (or its transformation, the standard deviation) is used as a measure of risk, because it is tractable when assets are combined into portfolios. Often, the historical variance and covariance of returns is used as a proxy for the forward-looking versions of these quantities, but other, more sophisticated methods are available.
Economist Harry Markowitz introduced MPT or mean variance framework more specifically in a 1952 paper, for which he was later awarded a Nobel Memorial Prize in Economic Sciences; see Markowitz model.
In 1940, Bruno de Finetti published the mean-variance analysis method, in the context of proportional reinsurance, under a stronger assumption. Later work linked portfolio risk and expected return to asset pricing in equilibrium. The paper was obscure and only became known to economists of the English-speaking world in 2006.

== Mathematical model ==

=== Risk and Expected Return Analysis ===
Modern Portfolio Theory (MPT) assumes that risk averse investors will only accept higher volatility if compensated by higher expected returns. The return of an individual asset 

 R
 
 i

 {\displaystyle R_{i}}
 
 is defined as the Total Net Return.
Depending on the asset class, the income component 

 D
 
 t

 {\displaystyle D_{t}}
 
 and the price 

 P

 {\displaystyle P}
 
 are defined specifically:

For Stocks: 

 D
 
 t

 {\displaystyle D_{t}}
 
 represents dividends.
For Bonds: 

 D
 
 t

 {\displaystyle D_{t}}
 
 represents coupon payments, and the prices 

 P

 {\displaystyle P}
 
 are treated as Dirty Prices (Clean Price + Accrued interest 

 S
 =
 K
 ⋅

 f
 100

 ⋅

 A
 D

 {\displaystyle S=K\cdot {\frac {f}{100}}\cdot {\frac {A}{D}}}
 
).

==== Definition of Variables (in Order of Formula) ====
To reflect realistic net performance, the components of the return formula are defined as follows:

 P

 {\displaystyle P}
 
 (Market Price): The quoted price of the asset at the end of the period (

 P
 
 t

 {\displaystyle P_{t}}
 
) and the beginning (

 P
 
 t
 −
 1

 {\displaystyle P_{t-1}}
 
).

 S

 {\displaystyle S}
 
 (Accrued Interest): Calculated as 

 K
 ⋅

 f
 100

 ⋅

 A
 D

 {\displaystyle K\cdot {\frac {f}{100}}\cdot {\frac {A}{D}}}
 
, where 

 K

 {\displaystyle K}
 
 is the nominal value, 

 f

 {\displaystyle f}
 
 is the coupon rate, and 

 A
 
 /
 
 D

 {\displaystyle A/D}
 
 is the day-count fraction.

 C
 
 s
 a
 l
 e

 {\displaystyle C_{sale}}
 
 / 

 C
 
 b
 u
 y

 {\displaystyle C_{buy}}
 
 (Transaction Costs): Includes brokerage commissions, exchange fees, financial transaction taxes, and custody fees prorated over the holding period.

 D
 
 t

 {\displaystyle D_{t}}
 
 (Distributions): The universal symbol for periodic income, such as dividends for stocks or coupon payments for bonds.

==== Practical Application: Bonds vs. Stocks ====
While the mathematical structure of MPT is identical for all assets, the calculation of 

 R
 
 i

 {\displaystyle R_{i}}
 
 for bonds must account for the pull-to-par effect and day-count conventions. This ensures that the portfolio weights 

 w
 
 i

 {\displaystyle w_{i}}
 
 reflect the true Fair Market Value (Dirty Price) of the holdings at any given time 

 t

 {\displaystyle t}
 
.

== Diversification ==
An investor can reduce portfolio risk (specifically the portfolio standard deviation 

 σ
 
 p

 {\displaystyle \sigma _{p}}
 
) by holding combinations of instruments that are not perfectly positively correlated (

 ρ
 
 i
 j

 <
 1

 {\displaystyle \rho _{ij}<1}
 
). This occurs because the variance of a diversified portfolio depends more on the covariance between assets than on the individual variances of the assets themselves.

In reality, most assets have a correlation 

 0
 <
 ρ
 <
 1

 {\displaystyle 0<\rho <1}
 
. Markowitz proved that as long as 

 ρ
 <
 1

 {\displaystyle \rho <1}
 
, the portfolio standard deviation will always be less than the weighted average of the individual assets' standard deviations, thereby creating a "free lunch" of risk reduction without necessarily sacrificing expected return.

=== Efficient frontier with no risk-free asset ===

The MPT is a mean-variance theory, and it compares the expected (mean) return of a portfolio with the standard deviation of the same portfolio. The image shows expected return on the vertical axis, and the standard deviation on the horizontal axis (volatility). Volatility is described by standard deviation and it serves as a measure of risk.
The 'return - standard deviation space' is sometimes called the space of 'expected return vs risk'. Every possible combination of risky assets, can be plotted in this risk-expected return space, and the collection of all such possible portfolios defines a region in this space.
The left boundary of this region is hyperbolic, and the upper part of the hyperbolic boundary is the efficient frontier in the absence of a risk-free asset (sometimes called "the Markowitz bullet"). Combinations along this upper edge represent portfolios (including no holdings of the risk-free asset) for which there is lowest risk for a given level of expected return. Equivalently, a portfolio lying on the efficient frontier represents the combination offering the best possible expected return for given risk level. The tangent to the upper part of the hyperbolic boundary is the capital allocation line (CAL). The vertex of the hyperbola represents the Global Minimum Variance Portfolio (GMVP), which is the portfolio with the lowest possible risk among all combinations of risky assets.

Matrices are preferred for calculations of the efficient frontier.
In matrix form, for a given "risk tolerance" 

 q
 ∈
 [
 0
 ,
 ∞
 )

 {\displaystyle q\in [0,\infty )}
 
, the efficient frontier is found by minimizing the following expression:

 w
 
 T

 Σ
 w
 −
 q
 
 R
 
 T

 w

 {\displaystyle w^{T}\Sigma w-qR^{T}w}

where

 w
 ∈

 R

 N

 {\displaystyle w\in \mathbb {R} ^{N}}
 
 is a vector of portfolio weights and 

 ∑
 
 i
 =
 1

 N

 w
 
 i

 =
 1.

 {\displaystyle \sum _{i=1}^{N}w_{i}=1.}
 
 (The weights can be negative);

 Σ
 ∈

 R

 N
 ×
 N

 {\displaystyle \Sigma \in \mathbb {R} ^{N\times N}}
 
 is the covariance matrix for the returns on the assets in the portfolio;

 q
 ≥
 0

 {\displaystyle q\geq 0}
 
 is a "risk tolerance" factor, where 0 results in the portfolio with minimal risk and 

 ∞

 {\displaystyle \infty }
 
 results in the portfolio infinitely far out on the frontier with both expected return and risk unbounded; and

 R
 ∈

 R

 N

 {\displaystyle R\in \mathbb {R} ^{N}}
 
 is a vector of expected returns.

 w
 
 T

 Σ
 w
 ∈
 
 R

 {\displaystyle w^{T}\Sigma w\in \mathbb {R} }
 
 is the variance of portfolio return.

 R
 
 T

 w
 ∈
 
 R

 {\displaystyle R^{T}w\in \mathbb {R} }
 
 is the expected return on the portfolio.
The above optimization finds the point on the frontier at which the inverse of the slope of the frontier would be q if portfolio return variance instead of standard deviation were plotted horizontally. The frontier in its entirety is parametric on q.
Harry Markowitz developed a specific procedure for solving the above problem, called the critical line algorithm, that can handle additional linear constraints, upper and lower bounds on assets, and which is proved to work with a semi-positive definite covariance matrix. Examples of implementation of the critical line algorithm exist in Visual Basic for Applications, in JavaScript and in a few other languages.
Also, many software packages, including MATLAB, Microsoft Excel, Mathematica and R, provide generic optimization routines so that using these for solving the above problem is possible, with potential caveats (poor numerical accuracy, requirement of positive definiteness of the covariance matrix...).
An alternative approach to specifying the efficient frontier is to do so parametrically on the expected portfolio return 

 R
 
 T

 w
 .

 {\displaystyle R^{T}w.}
 
 This version of the problem requires that we minimize

 w
 
 T

 Σ
 w

 {\displaystyle w^{T}\Sigma w}

subject to

 R
 
 T

 w
 =
 μ

 {\displaystyle R^{T}w=\mu }

and 

 ∑
 
 i
 =
 1

 N

 w
 
 i

 =
 1

 {\displaystyle \sum _{i=1}^{N}w_{i}=1}

for parameter 

 μ

 {\displaystyle \mu }
 
. This problem is easily solved using a Lagrange multiplier which leads to the following linear system of equations:

 [

 2
 Σ

 −
 R

 −

 1

 R
 
 T

 0

 0

 1

 T

 0

 0

 ]

 [

 w

 λ
 
 1

 λ
 
 2

 ]

 =

 [

 0

 μ

 1

 ]

 {\displaystyle {\begin{bmatrix}2\Sigma &-R&-{\bf {1}}\\R^{T}&0&0\\{\bf {1}}^{T}&0&0\end{bmatrix}}{\begin{bmatrix}w\\\lambda _{1}\\\lambda _{2}\end{bmatrix}}={\begin{bmatrix}0\\\mu \\1\end{bmatrix}}}

=== Two mutual fund theorem ===
A fundamental result of Markowitz's analysis is the two mutual fund theorem (also known as the separation theorem). This theorem mathematically states that any portfolio on the efficient frontier can be constructed as a linear combination of any two distinct portfolios already located on the frontier.
Mathematically, if 

 P
 
 1

 {\displaystyle P_{1}}
 
 and 

 P
 
 2

 {\displaystyle P_{2}}
 
 are two efficient portfolios, then any third efficient portfolio 

 P
 
 t
 a
 r
 g
 e
 t

 {\displaystyle P_{target}}
 
 can be expressed as:

 P
 
 t
 a
 r
 g
 e
 t

 =
 α
 
 P
 
 1

 +
 (
 1
 −
 α
 )
 
 P
 
 2

 {\displaystyle P_{target}=\alpha P_{1}+(1-\alpha )P_{2}}
 
where 

 α

 {\displaystyle \alpha }
 
 is the weighting factor. Because the underlying assets in 

 P
 
 1

 {\displaystyle P_{1}}
 
 and 

 P
 
 2

 {\displaystyle P_{2}}
 
 are valued based on their Total Net Return (including capital gains, dividends, and interest, net of transaction costs), the resulting combination 

 P
 
 t
 a
 r
 g
 e
 t

 {\displaystyle P_{target}}
 
 inherently accounts for all income streams and expenses.
This implies that in the absence of a risk-free asset, an investor can achieve any optimal risk-return profile using only two "mutual funds" (the basis portfolios). The composition depends on the target location relative to the two funds:

Long Positions (

 0
 <
 α
 <
 1

 {\displaystyle 0<\alpha <1}
 
): If the target portfolio 

 P
 
 t
 a
 r
 g
 e
 t

 {\displaystyle P_{target}}
 
 lies on the frontier segment between 

 P
 
 1

 {\displaystyle P_{1}}
 
 and 

 P
 
 2

 {\displaystyle P_{2}}
 
, the investor allocates a positive fraction 

 α

 {\displaystyle \alpha }
 
 to Fund 1 and 

 1
 −
 α

 {\displaystyle 1-\alpha }
 
 to Fund 2. No borrowing or short-selling is required.
Short Selling and Leverage: If the target lies on the frontier curve but outside the segment between the two funds, the investor must use short-selling:
Shorting Fund 2 (

 α
 >
 1

 {\displaystyle \alpha >1}
 
): To achieve a return higher than both 

 P
 
 1

 {\displaystyle P_{1}}
 
 and 

 P
 
 2

 {\displaystyle P_{2}}
 
 (assuming 

 E
 (
 
 R
 
 1

 )
 >
 E
 (
 
 R
 
 2

 )

 {\displaystyle E(R_{1})>E(R_{2})}
 
), the investor sells Fund 2 short (negative weight) and invests more than 100% of their capital into Fund 1.
Shorting Fund 1 (

 α
 <
 0

 {\displaystyle \alpha <0}
 
): To achieve a return lower than both funds (or to minimize risk beyond the span), the investor sells Fund 1 short and invests the proceeds into Fund 2.
This theorem is significant because it simplifies the complex optimization problem: once the frontier is identified, an investor no longer needs to analyze every individual asset (stock, bond, etc.), but only needs to choose the right mix of two frontier portfolios to satisfy their specific risk tolerance.

=== Risk-free asset and the capital allocation line ===

The risk-free asset is the theoretical asset that pays a deterministic risk-free rate. In practice, short-term government securities, such as US Treasury bills, serve as a proxy for the risk-free asset due to their fixed interest payments and negligible default risk. By definition, the risk-free asset has zero variance in returns if held to maturity and remains uncorrelated with any risky asset or portfolio. Consequently, when combined with a risky portfolio, the resulting change in expected return is linearly related to the change in risk as the allocation proportions vary.
The introduction of a risk-free asset transforms the efficient frontier into a linear half-line tangent to the Markowitz bullet at the portfolio with the highest Sharpe ratio. The vertical intercept of this line represents a portfolio allocated 100% to the risk-free asset 

 R
 
 F

 {\displaystyle R_{F}}
 
. The tangency point denotes a portfolio with 100% investment in risky assets, while segments between the intercept and tangency represent lending portfolios (long 

 R
 
 F

 {\displaystyle R_{F}}
 
). Points extending beyond the tangency point represent borrowing portfolios, where the investor leverages the risky tangency portfolio by shorting the risk-free asset. This efficient locus is defined as the capital allocation line (CAL), expressed by the formula:

In this context, P represents the tangency portfolio of risky assets, F denotes the risk-free asset, and C is the combined portfolio. The introduction of 

 R
 
 F

 {\displaystyle R_{F}}
 
 improves the investment opportunity set because the CAL provides a higher expected return for every level of risk compared to the risky-only hyperbola. The principle that all investors can achieve their optimal risk-return profile using only the risk-free asset and a single risky fund is known as the Mutual fund separation theorem, specifically the one-fund theorem.

=== Geometric intuition ===
The efficient frontier can be pictured as a problem in quadratic curves. On the market, we have the assets 

 R
 
 1

 ,
 
 R
 
 2

 ,
 …
 ,
 
 R
 
 n

 {\displaystyle R_{1},R_{2},\dots ,R_{n}}
 
. We have some funds, and a portfolio is a way to divide our funds into the assets. Each portfolio can be represented as a vector 

 w
 
 1

 ,
 
 w
 
 2

 ,
 …
 ,
 
 w
 
 n

 {\displaystyle w_{1},w_{2},\dots ,w_{n}}
 
, such that 

 ∑
 
 i

 w
 
 i

 =
 1

 {\displaystyle \sum _{i}w_{i}=1}
 
, and we hold the assets according to 

 w
 
 T

 R
 =
 
 ∑
 
 i

 w
 
 i

 R
 
 i

 {\displaystyle w^{T}R=\sum _{i}w_{i}R_{i}}
 
.

==== Markowitz bullet ====

Since we wish to maximize expected return while minimizing the standard deviation of the return, we are to solve a quadratic optimization problem:

 {

 E
 [
 
 w
 
 T

 R
 ]
 =
 μ

 min
 
 σ
 
 2

 =
 V
 a
 r
 [
 
 w
 
 T

 R
 ]

 ∑
 
 i

 w
 
 i

 =
 1

 {\displaystyle {\begin{cases}E[w^{T}R]=\mu \\\min \sigma ^{2}=Var[w^{T}R]\\\sum _{i}w_{i}=1\end{cases}}}
 
Portfolios are points in the Euclidean space 

 R

 n

 {\displaystyle \mathbb {R} ^{n}}
 
. The third equation states that the portfolio should fall on a plane defined by 

 ∑
 
 i

 w
 
 i

 =
 1

 {\displaystyle \sum _{i}w_{i}=1}
 
. The first equation states that the portfolio should fall on a plane defined by 

 w
 
 T

 E
 [
 R
 ]
 =
 μ

 {\displaystyle w^{T}E[R]=\mu }
 
. The second condition states that the portfolio should fall on the contour surface for 

 ∑
 
 i
 j

 w
 
 i

 ρ
 
 i
 j

 w
 
 j

 {\displaystyle \sum _{ij}w_{i}\rho _{ij}w_{j}}
 
 that is as close to the origin as possible. Since the equation is quadratic, each such contour surface is an ellipsoid (assuming that the covariance matrix 

 ρ
 
 i
 j

 {\displaystyle \rho _{ij}}
 
 is invertible). Therefore, we can solve the quadratic optimization graphically by drawing ellipsoidal contours on the plane 

 ∑
 
 i

 w
 
 i

 =
 1

 {\displaystyle \sum _{i}w_{i}=1}
 
, then intersect the contours with the plane 

 {
 w
 :
 
 w
 
 T

 E
 [
 R
 ]
 =
 μ
 
 and 

 ∑
 
 i

 w
 
 i

 =
 1
 }

 {\displaystyle \{w:w^{T}E[R]=\mu {\text{ and }}\sum _{i}w_{i}=1\}}
 
. As the ellipsoidal contours shrink, eventually one of them would become exactly tangent to the plane, before the contours become completely disjoint from the plane. The tangent point is the optimal portfolio at this level of expected return.
As we vary 

 μ

 {\displaystyle \mu }
 
, the tangent point varies as well, but always falling on a single line (this is the two mutual funds theorem).
Let the line be parameterized as 

 {
 w
 +
 
 w
 ′
 
 t
 :
 t
 ∈
 
 R
 
 }

 {\displaystyle \{w+w't:t\in \mathbb {R} \}}
 
. We find that along the line,

 {

 μ

 =
 (
 
 w
 
 ′
 
 T

 E
 [
 R
 ]
 )
 t
 +
 
 w
 
 T

 E
 [
 R
 ]

 σ
 
 2

 =
 (
 
 w
 
 ′
 
 T

 ρ
 
 w
 ′
 
 )
 
 t
 
 2

 +
 2
 (
 
 w
 
 T

 ρ
 
 w
 ′
 
 )
 t
 +
 (
 
 w
 
 T

 ρ
 w
 )

 {\displaystyle {\begin{cases}\mu &=(w'^{T}E[R])t+w^{T}E[R]\\\sigma ^{2}&=(w'^{T}\rho w')t^{2}+2(w^{T}\rho w')t+(w^{T}\rho w)\end{cases}}}
 
giving a hyperbola in the 

 (
 σ
 ,
 μ
 )

 {\displaystyle (\sigma ,\mu )}
 
 plane. The hyperbola has two branches, symmetric with respect to the 

 μ

 {\displaystyle \mu }
 
 axis. However, only the branch with 

 σ
 >
 0

 {\displaystyle \sigma >0}
 
 is meaningful. By symmetry, the two asymptotes of the hyperbola intersect at a point 

 μ
 
 M
 V
 P

 {\displaystyle \mu _{MVP}}
 
 on the 

 μ

 {\displaystyle \mu }
 
 axis. The point 

 μ
 
 m
 i
 d

 {\displaystyle \mu _{mid}}
 
 is the height of the leftmost point of the hyperbola, and can be interpreted as the expected return of the global minimum-variance portfolio (global MVP).

==== Tangency portfolio ====
The tangency portfolio exists if and only if 

 μ
 
 R
 F

 <
 
 μ
 
 M
 V
 P

 {\displaystyle \mu _{RF}<\mu _{MVP}}
 
.
In particular, if the risk-free return is greater or equal to 

 μ
 
 M
 V
 P

 {\displaystyle \mu _{MVP}}
 
, then the tangent portfolio does not exist. The capital market line (CML) becomes parallel to the upper asymptote line of the hyperbola. Points on the CML become impossible to achieve, though they can be approached from below.
It is usually assumed that the risk-free return is less than the return of the global MVP, in order that the tangency portfolio exists. However, even in this case, as 

 μ
 
 R
 F

 {\displaystyle \mu _{RF}}
 
 approaches 

 μ
 
 M
 V
 P

 {\displaystyle \mu _{MVP}}
 
 from below, the tangency portfolio diverges to a portfolio with infinite return and variance. Since there are only finitely many assets in the market, such a portfolio must be shorting some assets heavily while longing some other assets heavily. In practice, such a tangency portfolio would be impossible to achieve, because one cannot short an asset too much due to short sale constraints, and also because of price impact, that is, longing a large amount of an asset would push up its price, breaking the assumption that the asset prices do not depend on the portfolio.

==== Non-invertible covariance matrix ====
If the covariance matrix is not invertible, then there exists some nonzero vector 

 v

 {\displaystyle v}
 
, such that 

 v
 
 T

 R

 {\displaystyle v^{T}R}
 
 is a random variable with zero variance—that is, it is not random at all.
Suppose 

 ∑
 
 i

 v
 
 i

 =
 0

 {\displaystyle \sum _{i}v_{i}=0}
 
 and 

 v
 
 T

 R
 =
 0

 {\displaystyle v^{T}R=0}
 
, then that means one of the assets can be exactly replicated using the other assets at the same price and the same return. Therefore, there is never a reason to buy that asset, and we can remove it from the market.
Suppose 

 ∑
 
 i

 v
 
 i

 =
 0

 {\displaystyle \sum _{i}v_{i}=0}
 
 and 

 v
 
 T

 R
 ≠
 0

 {\displaystyle v^{T}R\neq 0}
 
, then that means there is free money, breaking the no arbitrage assumption.
Suppose 

 ∑
 
 i

 v
 
 i

 ≠
 0

 {\displaystyle \sum _{i}v_{i}\neq 0}
 
, then we can scale the vector to 

 ∑
 
 i

 v
 
 i

 =
 1

 {\displaystyle \sum _{i}v_{i}=1}
 
. This means that we have constructed a risk-free asset with return 

 v
 
 T

 R

 {\displaystyle v^{T}R}
 
. We can remove each such asset from the market, constructing one risk-free asset for each such asset removed. By the no arbitrage assumption, all their return rates are equal. For the assets that still remain in the market, their covariance matrix is invertible.

== Asset pricing ==
The above analysis describes the optimal behavior of an individual investor. Asset pricing theory builds on this analysis, allowing MPT to derive the required expected return for a correctly priced asset in this context.
Intuitively, in a perfect market with rational investors, if a security was expensive relative to others—providing too much risk for the price—demand would fall and its price would drop. Conversely, if an asset were cheap, demand and price would increase. This process continues until the market reaches a state of "market equilibrium". In this equilibrium, relative supplies equal relative demands. Since everyone holds the risky assets in identical proportions (the tangency portfolio), the risky assets' prices and expected returns adjust until the ratios in the tangency portfolio match the ratios of assets supplied to the market.

=== Systematic risk and specific risk ===

The total risk of an individual asset or portfolio is decomposed into two distinct components: specific risk and systematic risk.

Specific risk (also known as diversifiable, unique, or idiosyncratic risk) is associated with individual assets. Within a portfolio, these risks can be mitigated through diversification, as the unique price movements of uncorrelated assets tend to offset each other.
Systematic risk (also known as market risk or non-diversifiable risk) refers to the risk common to all securities in a given market, driven by macroeconomic factors.
Because rational investors can eliminate unique risk at no cost through diversification, the market only provides a risk premium for bearing systematic risk. This implies that an asset's expected return is not determined by its total variance, but specifically by its covariance with the market portfolio. Consequently, the equilibrium price of an asset must adjust until its risk-adjusted return aligns with the Security Market Line shown in the diagram. Under these assumptions, assets with the same Beta must offer the same expected return, regardless of their individual specific risk profiles. This fundamental distinction serves as the basis for modern portfolio management, where the goal is to optimize the exposure to rewarded systematic factors while neutralizing unrewarded idiosyncratic noise.

=== Capital asset pricing model ===

The CAPM derives the theoretical required expected return for an asset given the risk-free rate and the market risk as a whole. It is formally defined by the Security Market Line (SML):

==== Derivation of the CAPM Equation ====
The following table outlines the marginal impact of adding an asset a to the market portfolio m. In equilibrium, the marginal gain in expected return per unit of marginal risk must be identical for all assets.

==== Estimation and Application ====
The CAPM equation is estimated statistically using the Security Characteristic Line (SCL), which regresses the excess return of a stock against the excess return of the market:

Once the required expected return 

 E
 (
 
 R
 
 i

 )

 {\displaystyle E(R_{i})}
 
 is established, it is used as the discount rate to determine the asset's intrinsic value based on future cash flows (CF):

An asset is considered **undervalued** if its calculated 

 V
 a
 l
 u
 
 e
 
 0

 {\displaystyle Value_{0}}
 
 is higher than the current market price, and **overvalued** if the price exceeds this intrinsic value.

== Criticisms ==
Despite its theoretical importance, critics of MPT question whether it is an ideal investment tool, because its model of financial markets does not match the real world in many ways.
The risk, return, and correlation measures used by MPT are based on expected values, which means that they are statistical statements about the future (the expected value of returns is explicit in the above equations, and implicit in the definitions of variance and covariance). Such measures often cannot capture the true statistical features of the risk and return which often follow highly skewed distributions (e.g., the log-normal distribution) and can give rise to, besides reduced volatility, also inflated growth of return. In practice, investors must substitute predictions based on historical measurements of asset return and volatility for these values in the equations. Very often such expected values fail to take account of new circumstances that did not exist when the historical data was generated. An optimal approach to capturing trends, which differs from Markowitz optimization by utilizing invariance properties, is also derived from physics. Instead of transforming the normalized expectations using the inverse of the correlation matrix, the invariant portfolio employs the inverse of the square root of the correlation matrix. The optimization problem is solved under the assumption that expected values are uncertain and correlated. The Markowitz solution corresponds only to the case where the correlation between expected returns is similar to the correlation between returns.
More fundamentally, investors are stuck with estimating key parameters from past market data because MPT attempts to model risk in terms of the likelihood of losses, but says nothing about why those losses might occur. The risk measurements used are probabilistic in nature, not structural. This is a major difference as compared to many engineering approaches to risk management.

Options theory and MPT have at least one important conceptual difference from the probabilistic risk assessment done by nuclear power [plants]. A PRA is what economists would call a structural model. The components of a system and their relationships are modeled in Monte Carlo simulations. If valve X fails, it causes a loss of back pressure on pump Y, causing a drop in flow to vessel Z, and so on.
But in the Black–Scholes equation and MPT, there is no attempt to explain an underlying structure to price changes. Various outcomes are simply given probabilities. And, unlike the PRA, if there is no history of a particular system-level event like a liquidity crisis, there is no way to compute the odds of it. If nuclear engineers ran risk management this way, they would never be able to compute the odds of a meltdown at a particular plant until several similar events occurred in the same reactor design.

Mathematical risk measurements are also useful only to the degree that they reflect investors' true concerns—there is no point minimizing a variable that nobody cares about in practice. In particular, variance is a symmetric measure that counts abnormally high returns as just as risky as abnormally low returns. The psychological phenomenon of loss aversion is the idea that investors are more concerned about losses than gains, meaning that our intuitive concept of risk is fundamentally asymmetric in nature. There many other risk measures (like coherent risk measures) might better reflect investors' true preferences.

Modern portfolio theory has also been criticized because it assumes that returns follow a Gaussian distribution. Already in the 1960s, Benoit Mandelbrot and Eugene Fama showed the inadequacy of this assumption and proposed the use of more general stable distributions instead. Stefan Mittnik and Svetlozar Rachev presented strategies for deriving optimal portfolios in such settings. More recently, Nassim Nicholas Taleb has also criticized modern portfolio theory on this ground, writing:After the stock market crash (in 1987), they rewarded two theoreticians, Harry Markowitz and William Sharpe, who built beautifully Platonic models on a Gaussian base, contributing to what is called Modern Portfolio Theory. Simply, if you remove their Gaussian assumptions and treat prices as scalable, you are left with hot air. The Nobel Committee could have tested the Sharpe and Markowitz models—they work like quack remedies sold on the Internet—but nobody in Stockholm seems to have thought about it.

Contrarian investors and value investors typically do not subscribe to Modern Portfolio Theory. One objection is that the MPT relies on the efficient-market hypothesis and uses fluctuations in share price as a substitute for risk. Sir John Templeton believed in diversification as a concept and was one of the earliest investors to strategically allocate between stocks, bonds and cash. However, Templeton also felt the theoretical foundations of MPT were questionable, and concluded (as described by a biographer): "the notion that building portfolios on the basis of unreliable and irrelevant statistical inputs, such as historical volatility, was doomed to failure."
Daniel Peris states the earliest version of MPT was an important innovation in attempting to provide a systematic approach to risk and portfolio construction. However, Peris also believes MPT shows influence from broader intellectual trends from the 1950s and '60s that may be outdated, and has been distorted far beyond Markowitz's intention and so focused on advanced mathematics and share prices it loses sight of the fact stocks are minority ownership of companies. Due in part to his training as a historian before working in the finance industry, Peris also believes MPT and many other important concepts are ahistorical and additionally notes many of those who work in the industry typically have little interest in understanding the roots and development of the theories that underlie their career or evaluating if the concepts still have merit.
A few studies have argued that "naive diversification", splitting capital equally among available investment options, might have advantages over MPT in some situations.
When applied to certain universes of assets, the Markowitz model has been identified by academics to be inadequate due to its susceptibility to model instability which may arise, for example, among a universe of highly correlated assets.

== Extensions ==
Since MPT's introduction in 1952, many attempts have been made to improve the model, especially by using more realistic assumptions.
Post-modern portfolio theory extends MPT by adopting non-normally distributed, asymmetric, and fat-tailed measures of risk. This helps with some of these problems, but not others.
Black–Litterman model optimization is an extension of unconstrained Markowitz optimization that incorporates relative and absolute 'views' on inputs of risk and returns from.
The model is also extended by assuming that expected returns are uncertain, and the correlation matrix in this case can differ from the correlation matrix between returns.

== Connection with rational choice theory ==
Modern portfolio theory is inconsistent with main axioms of rational choice theory, most notably with monotonicity axiom, stating that, if investing into portfolio X will, with probability one, return more money than investing into portfolio Y, then a rational investor should prefer X to Y. In contrast, modern portfolio theory is based on a different axiom, called variance aversion,
and may recommend to invest into Y on the basis that it has lower variance. Maccheroni et al. described choice theory which is the closest possible to the modern portfolio theory, while satisfying monotonicity axiom. Alternatively, mean-deviation analysis
is a rational choice theory resulting from replacing variance by an appropriate deviation risk measure.

== Other applications ==
In the 1970s, concepts from MPT found their way into the field of regional science. In a series of seminal works, Michael Conroy modeled the labor force in the economy using portfolio-theoretic methods to examine growth and variability in the labor force. This was followed by a long literature on the relationship between economic growth and volatility.
More recently, modern portfolio theory has been used to model the self-concept in social psychology. When the self attributes comprising the self-concept constitute a well-diversified portfolio, then psychological outcomes at the level of the individual such as mood and self-esteem should be more stable than when the self-concept is undiversified. This prediction has been confirmed in studies involving human subjects.
Recently, modern portfolio theory has been applied to modelling the uncertainty and correlation between documents in information retrieval. Given a query, the aim is to maximize the overall relevance of a ranked list of documents and at the same time minimize the overall uncertainty of the ranked list.

=== Project portfolios and other "non-financial" assets ===
Some experts apply MPT to portfolios of projects and other assets besides financial instruments. When MPT is applied outside of traditional financial portfolios, some distinctions between the different types of portfolios must be considered.

The assets in financial portfolios are, for practical purposes, continuously divisible while portfolios of projects are "lumpy". For example, while we can compute that the optimal portfolio position for 3 stocks is, say, 44%, 35%, 21%, the optimal position for a project portfolio may not allow us to simply change the amount spent on a project. Projects might be all or nothing or, at least, have logical units that cannot be separated. A portfolio optimization method would have to take the discrete nature of projects into account.
The assets of financial portfolios are liquid; they can be assessed or re-assessed at any point in time. But opportunities for launching new projects may be limited and may occur in limited windows of time. Projects that have already been initiated cannot be abandoned without the loss of the sunk costs (i.e., there is little or no recovery/salvage value of a half-complete project).
Neither of these necessarily eliminate the possibility of using MPT and such portfolios. They simply indicate the need to run the optimization with an additional set of mathematically expressed constraints that would not normally apply to financial portfolios.
Furthermore, some of the simplest elements of Modern Portfolio Theory are applicable to virtually any kind of portfolio. The concept of capturing the risk tolerance of an investor by documenting how much risk is acceptable for a given return may be applied to a variety of decision analysis problems. MPT uses historical variance as a measure of risk, but portfolios of assets like major projects do not have a well-defined "historical variance". In this case, the MPT investment boundary can be expressed in more general terms like "chance of an ROI less than cost of capital" or "chance of losing more than half of the investment". When risk is put in terms of uncertainty about forecasts and possible losses then the concept is transferable to various types of investment.

== See also ==
Outline of finance § Portfolio theory
Beta (finance)
Bias ratio (finance)
Black–Litterman model
Financial economics § Portfolio theory
Financial economics § Uncertainty
Financial risk management § Investment management
Intertemporal portfolio choice
Investment theory
Kelly criterion
Marginal conditional stochastic dominance
Markowitz model
Mutual fund separation theorem
Omega ratio
Post-modern portfolio theory
Sortino ratio
Treynor ratio
Two-moment decision models
Universal portfolio algorithm

== References ==

== Further reading ==
Lintner, John (1965). "The Valuation of Risk Assets and the Selection of Risky Investments in Stock Portfolios and Capital Budgets". The Review of Economics and Statistics. 47 (1): 13–39. doi:10.2307/1924119. JSTOR 1924119.
Sharpe, William F. (1964). "Capital asset prices: A theory of market equilibrium under conditions of risk". Journal of Finance. 19 (3): 425–442. doi:10.2307/2977928. hdl:10.1111/j.1540-6261.1964.tb02865.x. JSTOR 2977928.
Tobin, James (1958). "Liquidity preference as behavior towards risk" (PDF). The Review of Economic Studies. 25 (2): 65–86. doi:10.2307/2296205. JSTOR 2296205.
DeMiguel, V., Garlappi, L., Nogales, F. J., & Uppal, R. (2009). A generalized approach to portfolio optimization: Improving performance by constraining portfolio norms. Management science, 55(5), 798-812.

== External links ==

Macro-Investment Analysis, Prof. William F. Sharpe, Stanford University
Portfolio Optimization, Prof. Stephen P. Boyd, Stanford University
"New Approaches for Portfolio Optimization: Parting with the Bell Curve" — Interview with Prof. Svetlozar Rachev and Prof. Stefan Mittnik
"Bruno de Finetti and Mean-Variance Portfolio Selection Article by Mark Rubinstein on Bruno de Finetti's discovery and comments by Markowitz.
