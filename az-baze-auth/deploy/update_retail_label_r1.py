#!/usr/bin/env python3
"""AZ BAZE: retail paid caption and confirmed-value rendering only; no service restart."""
import os,re,sys,stat,hashlib,http.client,subprocess,tempfile,fcntl,shutil,json,sqlite3,pwd,grp,base64,zlib,pathlib
from pathlib import Path
PAYLOAD=json.loads(zlib.decompress(base64.b85decode('c-p;uYj4}gmf&CE<YI?po2Dfvoriq6J&MF6LS)G!$$7MG5R_Q58B-*ir2I&C7K8b+9~am^uz%rVfWf}7cYyr`x&LU-IaNg#Njd46!QBqp;-l(R)v5D7r}*om+>e80a%ZRak9yjpbNV-m^TLlJ&DXA37PDxd#p@(nu|Uh1AM7V_bg!+$h~@Wr!8Y2S7AN~LD{hnQ`T#E39b0MeZiO(GewKwSv(Muh`(+zuEZ4?iyuH(+aGA5!D%qsAHc7NJ3vc{_X|caydFrp2rE&0qR%Cvhhb%6%Z5$SsmSox{*}`qiSil0CPx?F#H))a;+N!uuVH7{t29~(7w?!CP8q2acf&RIrrIBC2nl?1bdAy4JJlFc!<zSN<1AAU%+f}j6nAtmzHTch4hb#(m&p9)6KfBbefxYs!VO*G&p(iQ77q@|5Y&V`?wR!radc3SXzBrGM`}4Q%&~yLZd3GN6$K&aHr*rpgy<T_Vzw<a?Yt5a_CQ~Cedl`c{#aibMUj2ygwcoUuw+Z={8FIpa-IX)22gC8$m?SZ?wmI`?{mvrWGP7(Y8|lh^<cWQ#KiI<-&0xJ@VFNY@#m<>r*W<&BqgFH6cWmZhqnjiQytEBZkc<ayljw$dND2-3t1CbA(mMQ|-PG}5PVK?6ZNxl32t1%q|GqH{pP^N)NbYa>2rf>hqshXZ8Jud&`lK4*zdM~M@q?X{sDq_u-(MSxn4h!X0Z+D+Adyr!yl_o4WT)Axh>XY2t*+I<f9BsfonGdLIn$<dH_MU?_~nunoKy_c(kD}I;=cDzW}|m=U69SHxO18`VGy;O<#2I=yn82r&w#<h4dWx|b9XS99-nxl$!H;A#!iP{ApHZX4cvHZwMl6e7Q>zn&B}KBgMmA@GA@Av=anDjC2tcfkZB1}5wcVHY`by3M`tvq&Ei!OFvB#f&bXfK=8qj^4Dnb_V&^(fCvPXy_Y-gaaXtX_c={d=VAg?fF;G1N5_1F<{?IiIz<`MZ!LJtPgjPg|#$e4_wZR0*d6;Gm*b9q`9zvyQ!Gf$VLWcJoTE~LR`l_>vK6Y>6>~!pkb?xbJkr$bfsi=$hoG!mBvU>%8e;_sC7gyL-+xYj|l4(iGV$e$<%C*}pEW-E_WIkxAB1~e^6d=jt72Vn@sHu0-U%b&k`2m8m4eWfS+7M<A_ZvTqwUlL>uqaT?l-+SOK@EU_OAx-Afog!oy4B?xfyI8ITZg9EAOP&Tj(pxH$?d84em0$qKU#D>8@`|MtHI3eFZktRb~+jG%l^rUI~g`%5)A<T%P9#p1~aot?PB4e^vA5&K=yDPIb*XyY6Wl;Ft=a8CV|@2VK&DnuSR262T9N(ZD`&5?nIyw{;!U-1m3%LbY0Biknf<}I;O45D|zwsN%at~VYGxAY~v`5uf-3*$QV%z|0(ZrjLmfrX8bQc-{2kf6+QF&4c&@gc(S>UlYsw)yVcbO?$+uLJe3!)hO6W@#(VsU)H~`7zmE^a1GtFf#THqH|IM{E|Ah{85#v?PiaXp7Eh?|p<rNTZa>K-X^=7T!aO-KS{v2v)c#{-fmVmgxZSabW0hd7^kGEUr_!xdxNxTj(;X*!7!__s1>E)bOV0{D#Zh@1waSm!51Q6JTH}VHp0=v%S4;hO9I%cavTZX`wQ3&Q=tof@IOAGPyM6^zQ*sYw!L6OkUCcosrc##48>H>bl#M@>d8gP2sw7Lb8l4aFx#x8NlOiRJyTrn_7lNHNz?`GqnY+*NmqhK9)z!2*|T;rf#9$v;EL9RnsLc#xD($6wog9&{P8Wb7SgG&<splrqUlCX5^r%B9z)@aIw1>igYX$)4jaua~EE||RgWt$W}LY5aEOls|exDVI&q+qMNji12|u?<X^SPKX&XW81{Mz|8%?&ZCA1=0{TKtV>hS0vRF;7vPEBT(9AT?`U;fh;2y?v+}&6fyF>q4SN?EnRFfTyaW(3(2l<DH#+l1#iMt$?G)%MGAr4t)gun0$usRO_(Ryy@pfCHNYrrU;uV}h{y%HWVSX(LJUL;P$4R?C1Hi@5>y7cw%h`z`Z4$!H%JwLF;Ep+5a!pUY{0KjlrSt^Un5{$%Dt{4^$t-N)D&gYtV4ZkeouLhr~RR{e}FcCXYPAD>^XwPTM3^5%mwZ!08Vb00qD3a4WK`0eRTFf$!*dC94BB^|I$Z~LIZSdz|YHZ(P@(VOCUT{!MSz-m<MhFzR`v+wLJFI{3<CVKtLgE7~g0>Dc^f=yErC&b!X6##P;kCSP$6<DD#FKMnV+#={Nvz)_wsRWRC>`{4fF^4b0mMVJ`q<!Ci%BL+9kKTamw627V8;C{nwDMhD^GK!>R;*}iCJT8d8oP0_@i<Y}j4nwAQiXu#uY|6%z4wz%3~CF#8#EG2x@^9^7`>?$03(4Hu^G8=t4`>37ylXh=JcB{K^-OK(Q**5<%#9jXt7~k%~61Vf|;H@`b0B(+3lL_xU$?V^Ocsdz<_!dO5uTs!h>lkGTZL?wn)y+h1*REruZJ&fWxykX08JUINI-+V7CBQIQqcw}5{gt1S<&%NX!d5!C;G%t_xg<r~PhtDH5LB9gkU||M93~7+u(o3WegrxzWU!;ethp}Y=ER*H%j?M$yacniYv?__#|>)%)2zHK*?gy%8O^8T{$ezpc$4V@Jh<sQcL<O`0^6UGFg9do3GWZuJC=ch0geX#;Wo79uTh7hBt+p5fLSAW`8F)BG{GKCngqcQ+<}-`_iAEtZ6i<vB;%5|*S|A!AfTc5st-15DJg@cBLs&nWRkI)J8eHlTfi{)^q)Y@GAB!P3m&Ku5Tv$XX`}Ai77Ru6*c~jiF7#f58FK{=meG*V(7dFYN0#>JF3RsbP{*LGYH_#zHVBK#2TAYmA`Lk+zhY=7tw0&Bu0YfHDPWkQW=a%}q>-RB?(HnDP_TxVI16pXqUhkm@mRYAhba^O5dsGj<Qnjvv&|C5MTe+-3dqX08<vqyIFCW1gF$c!u8=mxIfiIHZCDVZK~c?<21&qr1>5Z9JuvHNO5rJ_jRc%W4fPDo9Ol@F-GzzuIZW}LjLE&1aOZsaMwr+Fs@Y4S#rXpfFac2_(k>@xb8C*+kYDi*5>?&`bZERy9sbfTXYiiii`R`#)YuV|w|@@PSNKa$l_-U9Q;dAOUWa$!@{~cn);i6qn;6l^S+q9m?4gJ>d}}A$!fJvtd-7FVc%d8LYp$FRRE<xopobQ&jzqDat?-w}TF~~$&{QsiNadplG=4;n9-es#v_12dlqBg`brsXFK-if(1;dB&{DU_i%=(ML8?QebycxZ7y-EMr1wrxmr=wXVCF<c7jc~@zJP@RE9641CdENNY7LeIkeeJG+hT5GntQfLROuG?oeFMILDCm}(G#+wWlKI)ahoBrug0-d(khoJL^_{fs2ntt?%Lh16jOdgc`CiBw!#ujR!Gi%K{!H(8^$Vwa_*i-L5+CVKzx%_X4v)pUXugL2^}qh*AHV+jFaPlM&tLziZi@c;*Z)RO{^{#K!|(t4`X^lwvtRg5B|vE4+=nUS3-c(e=7tuzCj}vY%|W1~ghgew3EM;p4$hk-XjYrMd@Gi~Tb$Kreo+VX&;kUZpgQ8J1Rj7+2D=|oT~j8rGM=^ZW6*UQOrXF9ePZ1122osqg2-9w1Fx|N-BIrUg26r-x|4;*frIY^7~eG0EMOd6f$LG;N694+?`3&kn(FH;*&yZ_MK;7+yas=^@GH?Dzyv)pq>u5p6$2DzNL$B!;Nku&*BijJ=9;6u=yaZSU%WW{@yW9%ofj{<=ka*@8lH<uAa{=8l4XWRaazwaC5?KRH8PUxl1jNuNv;)H!v)DZ+zT#70G;jvYzhz>C)3%&n@>+?0~ajfcm45bc>c&#H~<lBNQX#{!jT6W8<qtuyDfaV2|&)E^#SLpe~){V_p}>sRMGYbI7Bq4?%-*bY%i}s(*uoxT8AFx)`<0#ox+>~zP*;Dslvb<9jY1;oh|VBR)t9e%V%fjkB}8|R-8Y&&>W}SBzxFj^yltEm86Z1FzYzLFiV<5;p)B#;AA=;4L%Ac%h@lQ@(v9R+)D*oj$ss-E`YJLuIQF5$#)E(uhLXL^?aPQ$d*vBUl{@x4<5U0YMym2z!pRz{fzcp+3aVy8^!BHc`}{2rfDO6OTD^DV)T$}li<(F@mpBu?=1>?ah!wTiNs@RZliM7KtdqwGg!Cud)Zye{cL4HfqyT0!&+bhDbQ3Bc*u+}3saqj?2dhKPb50Qn;@1#RP9w93)1jDcVr{<%{J(-@WB*PTU#1y&8R&S>%kU9;+4^zYR=WX*Erd7?TE9r_D2{KuNc1DfXh+>kJ%kY(qNLt8U}^MsR5ZAm}%9PxQb5&_!Q;Rbqs!tm-=DQm~+*1m1L-BK{YiRH=^||vR230#=J9Ty7R_RYWr%iRu5%WT-4MFqe#F^&W*F1HbOVQmrV)9*t)b>r1V~c`T%<NNQ8w95r9&N5^l|`1p+~feRFnAg8*d{Ib9QxBTdQq+aMq}xnY_$n+f+!Xdyel@(+J}3Ud0l^GDoQH5zlaz?BU11Vea!VIT$6Zd)mpvio{d7&pK~>Q?Y)U3`Yt;mz4$b@>>!z^rnD_7%Ge!b`9sjok=mHy{U+*yBqm5q_gmCu$;CE#LXgGK@i-3HnlY8%YsbQMM1%0PiJq08iL8$d+2PX2s#iey|}O?T?Ot4i|N0tn@|)Lj)myJ%7acyVu0}`J*Di#|GPPNfh(jJECz#itF}hHVB6<zSMD5#zJmtF_=<FvR%@Tgb4@*;pOjO8H8LDoQizsO~mFEP2INwvp54AOuRR65m^zUr60yYa(n)WXNJXin=l8>aA|-hpj`uGZlkKLSr6_0swm}NOCux3D`nY3)rya5O0idJ&IZ!enfD%85JHpMt%o%5McP6bxbZ5Bv-As^X<ZjB8H{<vjQ5Frbh>!mk57GVZ9<V_3NT^zb-N++Xh{)~PstV|$9Buik=9s=6a{>lt{1^MLqz8+#qP7T1vpva@-4d;S0h;7ow%L?*macLidz|HqFdE{1^d*#^|KiF_54x)XK$xLc{=I8gQxwMW0#D|on{-_{U9uW7TVDx83qA*?*FX4?Embd9QBp#wn)zIi^4CA&Tp3@)dd(l%~{TE%ZOW`6~G+OyyEJ02}(JpyZ}(1#Upz@250wqSWCl@8by1y@MicD01q)FG?{`|v4si6;Fd@u_$Fkx8c#I=24SCLDl&kcpk6-nHW+!#n=Z(woRa)G3T8k(15+B43}O$cw9Aq%fu&JWZ|SeDg-e2Y3{V}?BRPTF2b>joZ)wsZ6b-M6O=JTr=a@$1ZQm@8$0zhewAp46Dky3t8^JTwQ5O7CRt+z>!my~F_e&mCjuhXh^H@4JK}d-hL*5T&qs3^@9|OHmRMWwwU=kh+fJjT7$Fu2l!Jq2~Nm?BEpZAykXSR=6#sCQSUBJTl#1nYQ@{`%42O^;C=zEB6JJ@d091P`87K`(3#yme?g(0t~v2vI%W;SykFtyfTyj{uQDHjQp7c^E$99WzDvf+f`<6Ti4Y$+B;?wq3^yT{YnM{h6&^Ba8QN~C}o#H3X2&}=EOhM33;Flx$huqW*nM>a=~(a`%pBgc5dm%61N-1yl6?3_f^0iuec#FgQDZQUSyl|Y1<@?fCrn&MQ%LD%SVWJQjwW0WJqxF8yoOZZE^xTl-Ep91ZMN4=69jE$QxOJcC2oEsUoi^^#U=b>t*tn<QoFje(nx4An2;pM$`KVo;zb)X}!S?qzWV>~{5xa;)&#GQHWF~~R!)1XvBp#)?|k?-4>Wq$|4XOl)?oyDMV!$5y{9;1cpAz>pZ+OFH%Te)3!wtcuK%pZ|D>W}Ag85I`LAqS%Zv~#|Xioynhme@d2Lb(Bx!!VH1!7VUw4oZrp1O)pP29#C=!^XpOp4r<Cq1~g*u$(06Hlo^>D^^y?3Mo5$sVx~0B9lS_w)+S;NzJc9n=qHac>1*{{M8i*^dbSEVCPBc&-1`(%B8kQl>m%fyG+W)B+R*ULGPQX6@jR1<^20|EwD^{qGQ~#2OCQexa!;2_u8b_JuIPd4E^m2SL#sxiKHap9Z)Rg?D!bXkzxKe>WXb@@b=~rKB~pf`HLzObTaF|KJHU`!^;cU6^BbHNjx}vN}fBvKAa!MHzcPODFwJ%=1GKunC6!%F26xD7i?j%64b>@umi0hK<?+(4?kSr;)Pi=wgwRy^|8?ILO&mA3EY8Qh11Tl4g%kXnOYo|*9zz`xx}l(fqYPBW90yl55|M3On|EBED(?2!J|W|#Xg2aDbF9H!=u6@p$?3?&Qn^uSV^OxQq+=^cx+?`_;Sy5*h=7N9wSxXubO+_z*D33@88&lm9}cxZQt7=L34FRa_ZYF+9*2ktvj2zW3Nno3i^&SM;7&$IWf^$*7_?oApDI`{it#Jr^68n_Xce1R~_p^bG;X57BM8xQosWpWa-Eqf~u001nMK&bx+n(Ax_oTm^Su+)D>X^uPKL%B^b~GciWSQgLhK%PftGT((e<Nl9E^D&(%b0iHjp?gw)coJab{y^F=2h*<a}@jtE7wr=Hr(IqA>mN80=8?Ct!G3!3r6@z@j7#6=uw)7j|tXwn~hV5JRCIYy7b81}G~(t8i~n>*L*))MD3MHg|(v%NJk9e6Luq`4;QQ+}Iz?uWsc8_%~_@TVaDyqAFd2wC`^7wv$gSJ+pa&=9nmYrNt>Di#o*JdqCoOD!TRe`GbTt<4xskA@X8!*xH5=9omtQ`l9;y#(+NNitBTKuj&>r%BWzUOvHU^|%y_NPv&AjWdS&Fi>ieBq(wlp(&XDi3TprR+JNkSk33>IS^;S3!Hc%QUDs{K1Eo|d#>Hc5UJN5iBlt3K_>lfpjljmBg%aweI!c;gbao&NO-*rU3whndat91ZfW@t90T!4#ksjf%Bzz+d-lxw!2*-PTL-(cr_@;cTdgWl;sH?gF;YZBM53LXpf&6ld{8k0|FPCd1g@+nN?vnOC*P=y5$-bP04GWD3gd;``Gvdw5EyF(lyEN`V4k6`SJvcgM**{ny|Xs*F3O_tn!qJj0cYY;Gwv;j`WPZVOLrx)5{((O!4}#`B)&}Ds?-ktG232ux!=uws$;KY+5sRh#GrW!0yZadN5ZYRMi_BeB1435z-u>f0}KC}Y3>KRtjr^)9x0`#`0%fW+MbqIwT!Z`P84@0Sb&R_8pMvG(n6u=^(rnzI(8-IN`=4DL2P<Hve7=Knt>sGE~m|^1j3`rM~490bX}1;-u+w2oWCh!k-S{LRscXSsg|ow9w}c8ZE35BAhk(@I=W2-n>@LOE;=ku{5VbxH9Tp{Yz)M0s6Hdp&pP`r{QdRCua6JE=vLXEYQNgth&6xhr^LED*nuV~PMToxQ!3oz6FiQPqxmEYpSYJqSZ>-QlH+&Nv6xj=={T9bnkq+fb})U5=X<+@v~^|{;Y^RFc;Toox!YZ9V0FyB?ryN{bqJheDOp9CHoE@$?^<64@nLDalgp8?IRkRiH$ZwOX@h!`6t<c3#2Bj^-48p&u^?2KA<lxzHuVEEmkzN0<6s>e@KQb)+T1OQMc`6G(hu~9D4thhbE3C);LQ9haKa7}Nm9ok-2A5+a?Ib9+xeTF<uNsEm;OB|<5JFu_)H~>9CfGKcJ%0&La?LBe9<3|-60;c(d*^MRFYhKL~e2pmVL(R&p&%5HQ||soKB)<iI@~d1c9{j>k2e+vn9?2SeHt}Tb5maX4^}<tm@0FFyrFHl~09xnWm1YorcTb7mZMH%#C6m$kR_J?uQe1umEff`jg>k*k8Eba5O7@*)+BJL69?WkESR6*Vq6o4)+9&+j-3ald!Rq;{FlutN6;g-~j8#qxpO^d9Ccn>(l<MEYp&}h}IGP_V6Vg<}w{;mrHHwSk3*~0~33J5wC|lp8EEqy92f=x;GJs1We1*^tV~$fnSD^zKjmcQC5=tn7|VvM0hdSFH7vV?#H<)+!*d`csMn^hxoCSXcGob!M~Y*oGjkBi_w73Sa?B|K}6ycz<<wRlD?5j=>(DDiKE3w=`JR>jtp?yaAU|Ax4kV^wTv8ZzYPPY5&1ZO1jut|3vD!6OzCJzZs6&;$fCRz1(c=v?P12&0s{1dO&D9ePRiPB^TOjcizi!J+?v4@m9<R+acOGr`r}h~Zv157zb>6ig)8&?k!3Ukio0S&&&@r(6=Sqo1y|bFe}RiXef=lRfZIQR{g<!*<1haOtVMk|nqzuqsBRCS4gWVy8(6!@lG`xY6(ZVztJ6SMTI%!MK*V`rVCCEqR#%FvJ2L?F*0sqa&lGnCNr3rUWP&*`E0#Yax$R4`yQqSatu2#v%i62i^jO3mfVAlV)cZH?%;iBDJgx&PioDCr2TIe=AE|ZDiU4Uw!_-yQVU!C6k>p|eo82mF?E;c%rDi?Mwn{de>iiMvUsBNqrW?L7kMl=ESm?s#%T&-U7AfZ9{G@@H(*)|Z@#w9q)nwCu(2>B@dHr?v7q;$X=Dr$z*i&~J7kSYhx5CMJ+~#(XVLa)Nh9b>a*J`lWmMoyaKwX}eVJ6Xnmlaav0l@OAJbZ$2y$8zmEUi|OxI<<O5Vl7Jsh($6cCO=KDE&aMk86Xplv2EwF5RgT>J^dS9Hd@4$=v_}L*$FU(OpGAeTIbf`V7h4DKm11qG$snT8@5I6lvZ&XeTbf>_YPk)eZ(WJbo`ZfO4+<ku8h}Psx}Y2;2j8<xn6Mw<zynaFi1v=;y5zQpiiFi_z|N^aDQ)55yiFVBAf&Rt_JhZZG7{%9h=%`e<#l0uQKQ)M1-@nC5hx!%hcOeSgw_?H*%(>$SU(hr#PjcRJ*`Qd6IX4MT?7;LJ?=FacV&wQBlggZ8Q6Tg#f<@Et68G<@@Dx#X8imE(LnO;ST&<=I-d$W?`Qt!M2HoI(bo%JW1Nc{V|OvsD|N031aEQX@d%mzF*S!(k>_<kiR>59i+CO@H#bUgRExYbw(!oU`jn#P~j`3IFW+;%@*b{3xYGinXLl6+R#z2~DQ*goxflH@zGP4}B8S;e}9Iz7G>F8|c0A^2?6pHh|UE$%Uv~r#GF+S_+V&Gk5-`T6>xF-CYh+mnG%F8RZiSmK3S;N&jU2X1ef%t*V>#LQJP2TSOU3na`;YRV!gct5H4x*O>}y^b7MpIxh~(;opqr3k)ugCU__mwOg5=r0hgh<wX|y7Vxfwy?LN^=du8*+guaL86JC<X$+DkE0uS^$6B?HMDeOOOV$cm{0KL!lT<O4?l7r_bM}j~>j+hi=vUXZ4_Z+D;OhEJ=L3OAbM)Y8_s7E*&)3fnyH9+^4u5>{{As|R2QQu;9xh+J=yp2(@&$VmJbluAx?Vm%T&<UfPoH(yPlCf0d-nV}X59yGyNHBijO|M-P>rRNZ#Tx~Os^`?^oyzhw!Le}P|fDb0!o>*a<Dkn*!&Jy=oivL4?BlX_q&JtovvOPc~v)A@`Y`?JKQ`Nv_3It_N4pb$4-Y=C(v@8?u#eSpUP(yaJi#25v4Ru{}u&1M8U5{Gq9RV{uxXsi`jI%!zok6jL@YZV9I6nb}iM?m9jRqiTe1$s^;I@wI)l>x%a?IES*=}@&_K3{(094w7Z5*^bSND@Ze?%x)wL8dfUP~c!sO%ZdorY-NNq{*6QV{t+U_Jxby~*ib((JXl0H^uiq?mg*<rD$042CCYpz|lsvM^djkiJF@c9Uy2*rM2sP~k2B$-=f6LPN30(mP8!Qt)3-q@B=0Wk<mgl#`5eOOBkTqo5G70W^1O;13Bxp?3#{rg9Xp{yQ>9MNVjp934Z&Tz-<i51#wc8A{vze_PLuP=vyx^r?Wz|F5mNmKFDUjz?>t+q=Gk4Bne%_gMGC;faqiX|Un~h>3aGv4yE9ivw-jJ<%^e&dMZ80z+)`K<a7wrv20;f@dJG+)%MS4J)4#%Kl8@hmI=}?ce&c)H%26DzK^d$2zLQ)>Yr!jZ|mm~ZNdmAIlD2RgF?5)Mb!6t3Zbe93i!GT4786`{1hk7VWD`x^NHh3me1XX)9B0Ue3m$wEi-oWNqx?JD;8Gce{#^q3duuvBo=iCZx4q+bgIV&0-1mO;^hg$?}WuWl`ZiIpRbxdFHFpxx@v-O3Ar}(_^GEVr13_!S)^z7|&gD8P+TCrNLQ1)<kVsp1WRd#v+MQvgjjHmO{nXBR`i2^d`o7g^*NUNdcAtW_>JMFpEhD7#p%55QL5{u?1hpXj2(8S^2C7=jLuZ)m}Sk`M}O=q1&W$g*@l+uKkW{cT05B#@3NkFIKxnMn#9*B^a^r}@#!guOlFDM;)Zt27R{LRa0e>U9Z0&vL(N+O`6`ab@Uz^sHRxMC>sz|s?m^pp&?Kwy=GY_AP5jquYsB%MM11p#yb9LX`rm_(6^`JM>V@VEHAC1%$FA%caDkjt(PF&>EJA|imLXp_{ciI&!?y6$rV+(!j$f69Nl0XOvUS*P1M+|Leml(;xD$q@bj{&$VSe*gRHpZ@Znzy9;r|MT_FWs4ejEU?;Rhny6L{~MEPlDgoaqlal#keKi=>e+L-MxoQo7&Zusm;Ir4JRR29RUyLa;lCT%e?>&|7XIhs67q}yp8(vSD)+`n{d@6g#9ao8*?=b|7x_yTDHH1|`&(rLcI|KJksv;K9^(Pi2-s0tkYE>`jOyW`mYeYhI$MBeSD<%vFJl!{w|Or@8^BRyd2(h#P80r~IJR5X)m&a?>=IbnB8B*Ai$^Nxm<oLt4-c1ON>Dixe8nO#X|&=tTuF`$sGh_572TNX+@5~XQ=FB`5S1pfD0Jb1!yzo4J%pi)s#_hoXq@oj0f~6i9!I?3<ACZMo}P?H1LVqMQ0OIAbH-w<^e#nj2$HfiR_J?A$t~Gi1W4g8s?m1ft@ON(HV&T??K-{Q!3mp|pGqyIos9Fbbedw7jZwhhdz(I_*MQGYhi}kZQ4WEr8lIog;Le5fZ$AiDT3xvEx|^tuAQ#a;o}Nw?Eo!a@0F^_Y1hz<E1NS_S$C^ElK9NglD3Cd=vtf?YI3}v^I3-HX8K2Tin9*>)b4nErl*iRLMd>|4_*w56xMkv;wcaZyYl)a|>CDwpA!K&>wuQSd4e3E-Npva5yvlvn$oB!Sn6Gp2#vQyx*O&_R&@V)esFnyoH(YV=coS^XD8#QpV09XPhK(dDe$xdOx7`?bXN@IalvIRVb0^PemH-7tzUQV_ee|A=<%TDiXyykU%GkiWxeW1v+|=6+Y^CgK1<o_JPp8C60S6nLCiux-4LlVraxTD6#P7ACc>|k9NyhSUTW;?NJfXt;{bC+w?e=j&RK~i)`uf&}&UH({X#Hb*ApfrLWM-@Z#R^@me}TP6GyhBLQ=^m~<9!}5jsDdO>r*+6ob|hr`@U&aV$IwC2h)vIHICJu6)NnSAx3y0@n6fJfeLsawNgV7w6k|x;d&$Mp=K>;lOA^tt;e0m){{;b{(lVo(Vt8wA3<1Fq>Z(<^QK*~J3#F?QUjI|+tZUFQQGiyHWD=sJIa;SP}&<n)_YO0tnVQ!?deCF`vII^VU$o|^2uyEJmneXo#n}*^ynq5yDURdziYP6@H_6#*{@V8uJ<UdwzlQhY)lGLSh@@X=)JXgg5Ch$;cuLL;UCPUufECSdsspO*M(Os4K$?77vP$o?f=-5d5Z_Qj8}Vz4}@Vzv7ks`l{f_-8_TIY`u>#OLkHb}3Cj<OSTZAyeKMmJmSL89bj{pZF4f=vxwHSmJ3rs|_dj3k=@y4%R^Mm_)DQ*%74-W>Ie^6O!ooOwj2{#G^8Wyif*(5')).decode())
"""Presentation only. Keep the existing retail source/date policy and all other renderers."""
import re

def need(ok,msg):
    if not ok: raise RuntimeError(msg)

def unique(s,pat,what):
    matches=list(re.finditer(pat,s,re.S))
    need(len(matches)==1,'ANCHOR_MISMATCH_'+what)
    return matches[0]

DISPLAY="""/* Retail paid value, already validated for this column by the IDENT consumer. */
      const azRetailDisplayValue=v?.value;
      if(typeof azRetailDisplayValue==='number'&&Number.isFinite(azRetailDisplayValue)&&azRetailDisplayValue>=0){
        cell.textContent=fmtMoney(azRetailDisplayValue);
      }else{
        cell.innerHTML='<span class="empty">—</span>';
      }
      """

def patch_period(s):
    need('azRetailDisplayValue' not in s,'ALREADY_PATCHED_PERIOD')
    src=unique(s,r"window\.azManagementRetailPaid\?\.period\(x\.bounds\.from,x\.bounds\.to\):\(x\.monthly\?window\.azManagementRetailPaid\?\.month\(x\.target\):window\.azManagementRetailPaid\?\.exact\(x\.target\)\)",'RETAIL_SOURCE')
    row=unique(s,r"addMetric\(\s*tbody\s*,\s*['\"]Сопутствующие товары['\"]\s*,\s*['\"]row-general['\"]\s*,\s*columns\.map\(\(x,i\)=>\(\{\.\.\.x,a:x\.a\|\|\{\},retailSelected:selected\[i\]\}\)\)",'RETAIL_ROW')
    title=unique(s,r"cell\.title\s*=\s*window\.azManagementRetailPaid\?\.title\(v\)\s*\|\|\s*['\"]Нет подтверждённых зачтённых оплат за выбранный период['\"]\s*;",'RETAIL_TITLE')
    need(src.start()<row.start()<title.start() and title.start()-src.start()<2400,'RETAIL_SCOPE')
    # The rendered label is a small caption in this exact row, not a financial
    # field. Keep the old DOM metadata/data key and only change its text.
    lo=max(src.start()-350,0);hi=min(title.end()+450,len(s));block=s[lo:hi]
    need(block.count('Сопутствующие товары')==1,'RETAIL_LABEL_SCOPE')
    m=unique(block,r"(?P<q>['\"])Начислено(?P=q)",'RETAIL_CAPTION')
    caption_pos=lo+m.start()+1
    # Independently apply the two edits; preserve every remaining byte.
    edits=[(caption_pos,caption_pos+len('Начислено'),'Оплачено'),(title.start(),title.start(),DISPLAY)]
    out=s
    for a,b,v in sorted(edits,reverse=True):out=out[:a]+v+out[b:]
    restored=out.replace(DISPLAY,'',1)
    need(restored[:caption_pos]+restored[caption_pos:].replace('Оплачено','Начислено',1)==s,'PERIOD_SCOPE_PROOF')
    return out

def patch_index(s):
    need('retail-label=20270102-r1' not in s,'ALREADY_PATCHED_INDEX')
    m=unique(s,r'(<script\b[^>]*\bsrc=["\'](?:\./|/reports/)?period-view\.js)([^"\']*)(["\'][^>]*>\s*</script>)','INDEX_PERIOD_SCRIPT')
    need('crossyear=20270102-r1' in m.group(2),'CROSSYEAR_VERSION_MISSING')
    suffix='&amp;retail-label=20270102-r1'
    out=s[:m.start()]+m.group(1)+m.group(2)+suffix+m.group(3)+s[m.end():]
    need(out.replace(suffix,'',1)==s,'INDEX_SCOPE_PROOF')
    return out

def read(path):
    s=path.lstat();need(path.resolve()==path and stat.S_ISREG(s.st_mode) and s.st_nlink==1,'UNSAFE_FILE '+str(path))
    return path.read_bytes()
def metadata(path):
    s=path.lstat();return (s.st_uid,s.st_gid,stat.S_IMODE(s.st_mode),{k:os.getxattr(path,k) for k in os.listxattr(path)})
def replace(path,raw,meta):
    uid,gid,mode,attrs=meta
    fd,tmp=tempfile.mkstemp(prefix='.az-year-fact-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchown(f.fileno(),uid,gid);os.fchmod(f.fileno(),mode)
            f.write(raw);f.flush();os.fsync(f.fileno())
        for k,v in attrs.items():os.setxattr(tmp,k,v)
        os.replace(tmp,path)
        d=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(d)
        finally:os.close(d)
        need(metadata(path)==meta,'METADATA_READBACK '+path.name)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def health():
    need(subprocess.check_output(['systemctl','is-active',UNIT],text=True,timeout=10).strip()=='active','SERVICE_NOT_ACTIVE')
    c=http.client.HTTPConnection('127.0.0.1',8001,timeout=5)
    try:
        c.request('GET','/health',headers={'Host':'az-baze.ru'})
        need(c.getresponse().status==200,'HEALTH_FAILED')
    finally:c.close()

def audit(mode,candidate):
    pid=int(subprocess.check_output(['systemctl','show',SERVICE,'-p','MainPID','--value'],text=True).strip())
    need(pid>1,'SERVICE_PID_MISSING')
    env=(pathlib.Path('/proc')/str(pid)/'environ').read_bytes();settings={}
    for entry in env.split(b'\0'):
        if b'=' not in entry:continue
        k,v=entry.split(b'=',1)
        if k.startswith((b'AZBAZE_',b'AZ_BAZE_',b'AZ_',b'IDENT_')):
            try:settings[k.decode()]=v.decode()
            except UnicodeError:pass
    del env
    dbpath=pathlib.Path(settings.get('AZBAZE_DB','/var/lib/az-baze/auth.db'))
    need(dbpath.is_absolute() and dbpath.is_file(),'AUTH_DB_NOT_FOUND')
    uid=pwd.getpwnam('azadmin').pw_uid;gid=grp.getgrnam('www-data').gr_gid
    with tempfile.TemporaryDirectory(prefix='az-readonly-r6-') as tmp:
        d=pathlib.Path(tmp);os.chmod(d,0o700);dest=d/'auth-copy.db'
        src=sqlite3.connect(dbpath.as_uri()+'?mode=ro',uri=True,timeout=10);out=sqlite3.connect(str(dest),timeout=10)
        try:src.execute('PRAGMA query_only=ON');src.backup(out)
        finally:out.close();src.close()
        os.chmod(dest,0o600);os.chown(dest,uid,gid)
        def write(p,b):
            p.write_bytes(b);os.chmod(p,0o600);os.chown(p,uid,gid)
        for name in ('sandbox.py','shadow.py','xlsx_memory.py','retail_report.py'):write(d/name,PAYLOAD[name].encode())
        
        if mode=='PREFLIGHT':
            for name in ('report_storage.py','index.html'):write(d/name,candidate[name])
        write(d/'probe-file',b'probe');write(d/'credentials-test.key',base64.urlsafe_b64encode(os.urandom(32))+b'\n')
        os.chown(d,uid,gid)
        prefix=['runuser','-u','azadmin','-g','www-data','--',str(ROOT/'venv/bin/python'),'-B']
        print('AZ_RETAIL_PAID_SHADOW_BEGIN='+mode+'; NO_PRODUCTION_WRITES',flush=True)
        r=subprocess.run(prefix+[str(d/'shadow.py'),str(d),mode],cwd=ROOT,input=json.dumps(settings),text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=900,errors='replace')
        del settings
        prefixes=('AZ_AUDIT_KERNEL_ISOLATION=','AZ_R6_XLSX_SCRATCH=','AZ_AUDIT_INSTALLED_APP=','AZ_RETAIL_')
        lines=[l for l in r.stdout.splitlines() if l.startswith(prefixes)]
        for line in lines:print(line,flush=True)
        need(r.returncode==0 and any(l.startswith('AZ_RETAIL_PAID_SHADOW=PASS;') for l in lines),'SHADOW_TEST_FAILED; SEE_RESULTS')
    print('AZ_RETAIL_PAID_SHADOW_COMPLETE; AUTH_COPY_REMOVED; NO_REAL_ACCOUNTS; NO_PRODUCTION_WRITES',flush=True)


SITE=Path('/var/www/az-baze.ru/reports')
ROOT=APP=Path('/opt/az-baze-auth')
BACKUP=Path('/var/backups/az-baze')
SERVICE=UNIT='az-baze-auth.service'
BASE={'period-view.js':'e906eae86bf6f8901175a2412a658cad9a5f24a31196759644a26bb4aa7e6eda','index.html':'fca3bb6bfa37d4657ba0aa03a449bd1c005351d8fb2639de1a75a45e38f10d47'}
PROTECTED_EXPECTED={
    APP/'report_storage.py':'e0e3288133822bf8a8917f6778dcff004fc144efdd4d4496d17482484a872209',
    APP/'ident_retail.py':'5b3812ce38e43f42e82f6307b41c2f6b51f10a3b37a8bb17eb4aefeaacd8bfd2',
    APP/'retail_report.py':'27b9d3275f85c7a4c9828845a670f257aa7e4477244e2e5fbce86c6b46b72d48',
    SITE/'management-retail-paid.js':'616173b8c587b3ad975349d6a45b66e51e9191a2f1307b4a96fe169f5f030d6b',
    SITE/'management-monthly-plan.js':'602817702527fed2b769e9ef21f75fb47b35c40c68f6481e1a349ac5a60ab53c',
    SITE/'management-mobile-layout.js':'59265fe6faf6917c3843ea74140292467a52468d7e8822de9bc40dc7af564502',
}
WATCH=(*PROTECTED_EXPECTED,SITE/'doctor-balance.js',SITE/'management-ident-daily.js',SITE/'management-lab.js',SITE/'management-staff-layout.js',APP/'ident_az_reports.py',APP/'ident_az_v2.py',APP/'ident_ztl.py',APP/'az_readonly_access.py',APP/'completed_visit_totals.py',APP/'cash_payments.py',APP/'server.py',APP/'app.py')
ORDER=('period-view.js','index.html')

def sha(b):return hashlib.sha256(b).hexdigest()
def candidate(old):
    for n,h in BASE.items():need(sha(old[n])==h,'RUNTIME_HASH_CHANGED '+n+' '+sha(old[n]))
    p=old['period-view.js'].decode();i=old['index.html'].decode()
    result={'period-view.js':patch_period(p).encode(),'index.html':patch_index(i).encode()}
    need(all(result[n]!=old[n] for n in ORDER),'EMPTY_PATCH')
    need('azCompareCalendar' in p and 'azCompareCalendar' in result['period-view.js'].decode(),'CROSS_YEAR_MODE_CHANGED')
    need('management-retail-paid.js' in i and '· оплачено' in i,'SINGLE_DAY_RETAIL_LABEL_CHANGED')
    return result

def verify_watch(watched):
    need(all(read(p)==b for p,b in watched.items()),'PROTECTED_FILE_DRIFT')

def main():
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    for d in (SITE,ROOT,BACKUP):need(d.resolve()==d and d.is_dir(),'WRONG_PATH '+str(d))
    with open('/run/lock/az-retail-label-r1.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        health()
        watched={p:read(p) for p in WATCH}
        for p,h in PROTECTED_EXPECTED.items():need(sha(watched[p])==h,'PROTECTED_BASE_CHANGED '+p.name)
        paths={n:SITE/n for n in ORDER}
        old={n:read(p) for n,p in paths.items()}
        for n,b in old.items():print('BASE_SHA256 '+n+'='+sha(b),flush=True)
        if b'retail-label=20270102-r1' in old['index.html']:
            for previous in sorted(BACKUP.glob('retail-label-r1-*'),reverse=True):
                if previous.is_symlink() or not previous.is_dir():continue
                try:expected=candidate({n:read(previous/n) for n in ORDER})
                except (OSError,RuntimeError,ValueError):continue
                if expected==old:
                    audit('INSTALLED',{});verify_watch(watched);health();print('AZ_RETAIL_LABEL_R1=ALREADY_INSTALLED; EXACT_FILES; SOURCE_REAUDIT_PASS; NO_RESTART',flush=True);return
            raise RuntimeError('UNKNOWN_INSTALLED_VERSION')
        new=candidate(old)
        node=shutil.which('node')
        if node:subprocess.run([node,'--check','-'],input=new['period-view.js'],check=True,timeout=30);print('JAVASCRIPT_SYNTAX=PASS',flush=True)
        else:print('JAVASCRIPT_SYNTAX=LOCAL_PRETEST; NODE_NOT_INSTALLED_ON_SERVER',flush=True)
        print('AZ_RETAIL_LABEL_R1_PREFLIGHT=PASS; RETAIL_CAPTION_AND_PRESENTATION_ONLY; SOURCE_SELECTION_AND_OTHER_RENDERERS_BYTE_IDENTICAL; TWO_STATIC_FILES; NO_DATA_WRITES',flush=True)
        backup=Path(tempfile.mkdtemp(prefix='retail-label-r1-',dir=BACKUP))
        meta={n:metadata(p) for n,p in paths.items()}
        for n,b in old.items():
            target=backup/n;target.write_bytes(b);target.chmod(0o600);need(read(target)==b,'BACKUP_READBACK')
        print('BACKUP='+str(backup),flush=True)
        attempted=[]
        try:
            verify_watch(watched);need(all(read(paths[n])==old[n] and metadata(paths[n])==meta[n] for n in ORDER),'PREINSTALL_DRIFT')
            for n in ORDER:
                p=paths[n];need(read(p)==old[n] and metadata(p)==meta[n],'INSTALL_DRIFT '+n)
                attempted.append(n);replace(p,new[n],meta[n]);need(read(p)==new[n],'INSTALL_READBACK '+n)
                print('RUNTIME_SHA256 '+n+'='+sha(new[n]),flush=True)
            verify_watch(watched);health()
            # Exact received snapshot versus actual installed HTTP API in the
            # established isolated audit, without creating any real accounts.
            audit('INSTALLED',{})
            verify_watch(watched);need(all(read(paths[n])==new[n] for n in ORDER),'POSTCHECK_DRIFT');health()
            print('AZ_RETAIL_LABEL_R1=PASS; OPLACHENO; VERIFIED_IDENT_MONTH_VALUES; EXISTING_DATE_POLICY; NO_DUPLICATES; ALL_OTHER_RENDERERS_UNCHANGED; PROTECTED_FILES='+str(len(watched))+'; NO_DATA_WRITES; NO_SERVICE_RESTART; SERVICE_ACTIVE; BROWSER_VISUAL_NOT_RUN',flush=True)
        except BaseException:
            for n in reversed(attempted):
                p=paths[n];need(read(p) in (old[n],new[n]),'ROLLBACK_DRIFT '+n);replace(p,old[n],meta[n]);need(read(p)==old[n],'ROLLBACK_READBACK '+n)
            verify_watch(watched);health();print('ROLLBACK=PASS',flush=True);raise

if __name__=='__main__':main()
