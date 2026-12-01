# Narration for the two-minute ICC-12 video

One section per slide of `slides.tex`, in order. `build_video.py` speaks each section with
Windows text-to-speech and holds the slide for as long as its narration lasts. To use your own
voice, record one file per slide as `voice/slide1.wav` ... `voice/slide8.wav`; the build then uses
those recordings instead of the synthetic voice. Keep the total under 2:00.

## Slide 1
Hello. Our poster asks how competing electric-vehicle charging stations should set their prices
when drivers respond through a traffic network.

## Slide 2
Each station is a controller that wants to maximise its own profit. The plant is the network: road
flows, station queues, and drivers who switch routes gradually. Pricing becomes a game played through
a dynamic system.

## Slide 3
At every update, each station forecasts its profit at a slightly higher and a slightly lower price,
then takes a gradient step. Approach B looks a few intervals ahead; approach A looks all the way to
equilibrium.

## Slide 4
We prove three results. First, at fixed prices, traffic rest points solve a convex flow problem, and
the queue is the price of capacity. Second, shifting all prices equally changes no traffic. Third,
the pricing loop converges only below a critical gain, and a saturated station is never at rest.

## Slide 5
On our network, the critical gain is 0.207. Gains of 0.19 converge at the predicted rate. Gains of
0.22 oscillate, in both approaches.

## Slide 6
Look-ahead matters. A one-step forecast stops one part in a thousand away from the equilibrium.
Five steps or more reach it almost exactly.

## Slide 7
Capacity changes the picture. A saturated station raises its price by exactly the gain times its
capacity, so prices cycle. Even at fixed prices, the queue orbits the equilibrium of Theorem one.

## Slide 8
Finally, a station that loses all its customers sees a zero gradient, and its price stalls, although
this is not a Nash equilibrium. A longer forecast escapes it. Proofs and code are behind the QR code.
Thank you.
